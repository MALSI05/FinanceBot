import asyncio
import math
import os
import sqlite3
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if (ROOT / 'vendor').is_dir():
    sys.path.insert(0, str(ROOT / 'vendor'))
if (ROOT / 'sync-deps').is_dir():
    sys.path.insert(0, str(ROOT / 'sync-deps'))

from flask import Flask, jsonify, request
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, WebAppInfo
from aiogram.utils.web_app import safe_parse_webapp_init_data
from datetime import datetime, timezone
from telegram.ext import Application, MessageHandler, filters

DB = Path(os.environ.get('FINANCE_DB_PATH', str(ROOT / 'finance.db')))
CATEGORIES = ['Еда', 'Транспорт', 'Учёба', 'Развлечения', 'Другое']
MENU = ['Добавить доход', 'Добавить расход', 'Бюджет', 'Цели', 'История', 'Советы']


class Database(sqlite3.Connection):
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def connect():
    db = sqlite3.connect(DB, factory=Database)
    db.row_factory = sqlite3.Row
    db.executescript('''
        CREATE TABLE IF NOT EXISTS operations(id INTEGER PRIMARY KEY, user_id INTEGER, kind TEXT, amount REAL, category TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS goals(id INTEGER PRIMARY KEY, user_id INTEGER, name TEXT, amount REAL);
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, user_id INTEGER, text TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS settings(user_id INTEGER PRIMARY KEY, monthly_limit REAL NOT NULL DEFAULT 0);
    ''')
    for table, column, definition in [('goals','saved','REAL NOT NULL DEFAULT 0'), ('messages','reply','TEXT')]:
        if column not in {r['name'] for r in db.execute('PRAGMA table_info('+table+')')}:
            db.execute('ALTER TABLE '+table+' ADD COLUMN '+column+' '+definition)
    return db


def money(value):
    return f'{value:,.0f}'.replace(',', ' ') + ' ₸'


def budget(user):
    with connect() as db:
        rows = db.execute('SELECT kind, SUM(amount) total FROM operations WHERE user_id=? GROUP BY kind', (user,)).fetchall()
    totals = {r['kind']: r['total'] for r in rows}
    income = totals.get('income', 0)
    expense = totals.get('expense', 0)
    balance = income - expense
    return f'Доходы: {money(income)}\nРасходы: {money(expense)}\nОстаток: {money(balance)}'


def advice(user):
    with connect() as db:
        row = db.execute("SELECT category, SUM(amount) total FROM operations WHERE user_id=? AND kind='expense' GROUP BY category ORDER BY total DESC LIMIT 1", (user,)).fetchone()
    if not row:
        return 'Добавь расходы, и я подскажу, на чём можно сэкономить.'
    return f"Больше всего расходов в категории «{row['category']}» — {money(row['total'])}. Попробуй установить недельный лимит для этой категории."


def set_limit(user, amount):
    with connect() as db:
        db.execute('INSERT INTO settings(user_id,monthly_limit) VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET monthly_limit=excluded.monthly_limit', (user, amount))


def add_goal_progress(user, goal_id, amount):
    with connect() as db:
        cursor = db.execute('UPDATE goals SET saved=saved+? WHERE id=? AND user_id=?', (amount, goal_id, user))
        return cursor.rowcount == 1


def assistant_reply(user, query):
    q = query.lower().strip()
    result = report_query(user, q)
    if result is not None:
        return result
    if any(word in q for word in ('совет', 'эконом')):
        return advice(user)
    if any(word in q for word in ('баланс', 'остаток', 'бюджет')):
        return budget(user)
    if 'лимит' in q:
        with connect() as db:
            row = db.execute('SELECT monthly_limit FROM settings WHERE user_id=?', (user,)).fetchone()
        return 'Месячный лимит: ' + money(row[0]) if row and row[0] else 'Лимит пока не установлен.'
    if 'цел' in q:
        return report_query(user, 'мои цели')
    if 'доход' in q or 'заработ' in q:
        return report_query(user, 'доход за месяц')
    if 'расход' in q or 'потрат' in q:
        return report_query(user, 'расход за месяц')
    return 'Спроси о балансе, доходах, расходах, лимите или целях.'


def report_query(user, text):
    q = text.lower().strip()
    with connect() as db:
        if q in ('доходы', 'сколько заработал', 'доход за месяц'):
            row = db.execute("SELECT SUM(amount) FROM operations WHERE user_id=? AND kind='income' AND strftime('%Y-%m',created)=strftime('%Y-%m','now')", (user,)).fetchone()
            return 'Доходы за текущий месяц: ' + money(row[0] or 0)
        if q in ('расходы', 'сколько потратил', 'расход за месяц'):
            row = db.execute("SELECT SUM(amount) FROM operations WHERE user_id=? AND kind='expense' AND strftime('%Y-%m',created)=strftime('%Y-%m','now')", (user,)).fetchone()
            return 'Расходы за текущий месяц: ' + money(row[0] or 0)
        if q in ('мои цели', 'список целей'):
            rows = db.execute('SELECT name,amount FROM goals WHERE user_id=? ORDER BY id DESC', (user,)).fetchall()
            return '\n'.join(r['name'] + ' · ' + money(r['amount']) for r in rows) or 'Целей пока нет.'
        for category in CATEGORIES:
            if q in ('расходы ' + category.lower(), 'сколько на ' + category.lower()):
                row = db.execute("SELECT SUM(amount) FROM operations WHERE user_id=? AND kind='expense' AND lower(category)=lower(?)", (user, category)).fetchone()
                return category + ' · ' + money(row[0] or 0)
    return None


def keyboard():
    return ReplyKeyboardMarkup(
        [['Добавить доход', 'Добавить расход'], ['Бюджет', 'Цели'],
         ['История', 'Советы'], ['Помощник', 'Лимит'],
         ['Открыть FinanceBot', 'Главное меню']],
        resize_keyboard=True, is_persistent=True)


def goals_keyboard():
    return ReplyKeyboardMarkup([['Новая цель', 'Пополнить цель'], ['Главное меню']], resize_keyboard=True)


def history_keyboard():
    return ReplyKeyboardMarkup([['История сообщений', 'Очистить историю'], ['Главное меню']], resize_keyboard=True)


def mini_keyboard():
    url = os.environ.get('MINI_APP_URL', 'https://vermillion-chebakia-17e771.netlify.app')
    return InlineKeyboardMarkup([[InlineKeyboardButton('🚀 Открыть FinanceBot', web_app=WebAppInfo(url=url))]])

def handle(user, message, states):
    text = message.strip()
    if text == 'Очистить историю':
        return _handle(user, text, states)
    with connect() as db:
        cursor = db.execute('INSERT INTO messages(user_id,text) VALUES (?,?)', (user, text))
        message_id = cursor.lastrowid
    reply, start = _handle(user, text, states)
    with connect() as db:
        db.execute('UPDATE messages SET reply=? WHERE id=? AND user_id=?', (reply, message_id, user))
    return reply, start


def _handle(user, message, states):
    text = message.strip()
    if text in ['/start', 'Главное меню', '/help']:
        states.pop(user, None)
        return 'Привет! Нажми кнопку «Открыть FinanceBot», чтобы запустить приложение.', True
    if text == 'Очистить историю':
        states.pop(user, None)
        with connect() as db:
            db.execute('DELETE FROM messages WHERE user_id=?', (user,))
        return 'История сообщений очищена. Финансовые операции сохранены.', False
    if text in MENU[:2]:
        states[user] = {'kind': 'income' if text == MENU[0] else 'expense', 'step': 'amount'}
        return 'Введи сумму в тенге, например 2500.', False
    if text == 'Бюджет':
        return budget(user), False
    if text == 'История':
        with connect() as db:
            rows = db.execute('SELECT * FROM operations WHERE user_id=? ORDER BY id DESC LIMIT 15', (user,)).fetchall()
        return '\n'.join(f"{'+' if r['kind']=='income' else '−'}{money(r['amount'])} · {r['category']}" for r in rows) or 'Операций пока нет.', False
    if text == 'История сообщений':
        with connect() as db:
            rows = db.execute('SELECT text,reply FROM messages WHERE user_id=? ORDER BY id DESC LIMIT 10', (user,)).fetchall()
        return '\n'.join(r['text'] + (' — ' + r['reply'] if r['reply'] else '') for r in rows) or 'Сообщений пока нет.', False
    if text == 'Цели':
        with connect() as db:
            goals = db.execute('SELECT id,name,amount,saved FROM goals WHERE user_id=? ORDER BY id', (user,)).fetchall()
        states.pop(user, None)
        listing = '\n'.join(f"{g['id']}. {g['name']} · {money(g['saved'])} из {money(g['amount'])}" for g in goals)
        return (listing or 'Целей пока нет.') + '\nНапиши «Новая цель» или «Пополнить цель».', False
    if text == 'Новая цель':
        states[user] = {'step': 'goal_name'}
        return 'Как называется новая финансовая цель?', False
    if text == 'Пополнить цель':
        states[user] = {'step': 'goal_id'}
        return 'Введи номер цели из списка «Цели».', False
    if text == 'Лимит':
        states[user] = {'step': 'limit'}
        return 'Введи месячный лимит расходов.', False
    if text == 'Помощник':
        states[user] = {'step': 'ask'}
        return 'Напиши вопрос о бюджете.', False
    if text == 'Советы':
        return advice(user), False
    state = states.get(user, {})
    if not state:
        result = report_query(user, text)
        if result is not None:
            return result, False
    if state.get('step') == 'goal_name':
        state.update(name=text[:80], step='goal_amount')
        return 'Сколько нужно накопить? Введи сумму.', False
    if state.get('step') == 'ask':
        states.pop(user, None)
        return assistant_reply(user, text), False
    if state.get('step') == 'goal_id':
        if not text.isdigit():
            return 'Введи номер цели.', False
        with connect() as db:
            goal = db.execute('SELECT id FROM goals WHERE id=? AND user_id=?', (int(text), user)).fetchone()
        if not goal:
            return 'Цель не найдена. Проверь номер.', False
        state.update(goal_id=goal['id'], step='goal_add')
        return 'Введи сумму пополнения.', False
    if state.get('step') in ('amount', 'goal_amount', 'goal_add', 'limit'):
        try:
            amount = float(text.replace(',', '.').replace(' ', ''))
            if not 0 < amount <= 1e12:
                raise ValueError
        except ValueError:
            return 'Введи положительную сумму числом.', False
        if state['step'] == 'limit':
            set_limit(user, amount)
            states.pop(user, None)
            return 'Лимит сохранён: ' + money(amount), False
        if state['step'] == 'goal_add':
            add_goal_progress(user, state['goal_id'], amount)
            states.pop(user, None)
            return 'Цель пополнена на ' + money(amount), False
        if state['step'] == 'goal_amount':
            with connect() as db:
                db.execute('INSERT INTO goals(user_id,name,amount) VALUES (?,?,?)', (user, state['name'], amount))
            states.pop(user, None)
            return 'Цель сохранена: ' + money(amount), False
        state.update(amount=amount, step='category')
        return 'Укажи категорию или напиши её названием: ' + ', '.join(CATEGORIES), False
    if state.get('step') == 'category':
        with connect() as db:
            db.execute('INSERT INTO operations(user_id,kind,amount,category) VALUES (?,?,?,?)', (user, state['kind'], state['amount'], text[:80]))
        states.pop(user, None)
        return 'Операция сохранена.\n' + budget(user), False
    lower = text.lower()
    if 'баланс' in lower or 'бюджет' in lower:
        return budget(user), False
    if 'совет' in lower or 'эконом' in lower:
        return advice(user), False
    return 'Не понял запрос. Выбери раздел в меню или напиши «бюджет».', False


async def on_message(update, context):
    if not update.effective_message or not update.effective_user:
        return
    states = context.application.bot_data.setdefault('states', {})
    text = update.effective_message.text
    if text == 'Открыть FinanceBot':
        markup = mini_keyboard()
        caption = 'Открой приложение:' if os.environ.get('MINI_APP_URL') else 'Старая версия приложения пока без синхронизации. Открыть:'
        await update.effective_message.reply_text(caption, reply_markup=markup)
        return
    reply, start = handle(update.effective_user.id, text, states)
    markup = goals_keyboard() if text == 'Цели' else history_keyboard() if text == 'История' else keyboard()
    await update.effective_message.reply_text(reply, reply_markup=markup)
    if start:
        markup = mini_keyboard()
        if markup:
            caption = 'Или открой приложение:' if os.environ.get('MINI_APP_URL') else 'Старая версия приложения пока без синхронизации. Открыть:'
            await update.effective_message.reply_text(caption, reply_markup=markup)


def poll():
    asyncio.set_event_loop(asyncio.new_event_loop())
    application = Application.builder().token(os.environ['BOT_TOKEN']).build()
    application.add_handler(MessageHandler(filters.TEXT, on_message))
    application.run_polling(stop_signals=None, close_loop=False)


web = Flask(__name__, static_folder=str(ROOT / 'static'), static_url_path='')
web.config['MAX_CONTENT_LENGTH'] = 32768


def telegram_user(init_data):
    token = os.environ.get('BOT_TOKEN')
    if not token or not isinstance(init_data, str) or not init_data:
        return None
    try:
        parsed = safe_parse_webapp_init_data(token=token, init_data=init_data)
        age = (datetime.now(timezone.utc) - parsed.auth_date).total_seconds()
        if not parsed.user or not 0 <= age <= 86400:
            return None
        return parsed.user.id
    except (ValueError, TypeError, AttributeError):
        return None


def snapshot(user):
    with connect() as db:
        operations = [dict(r) for r in db.execute('SELECT id,kind,amount,category,created AS date FROM operations WHERE user_id=? ORDER BY id DESC', (user,))]
        goals = [dict(r) for r in db.execute('SELECT id,name,amount,saved FROM goals WHERE user_id=? ORDER BY id', (user,))]
        messages = [dict(r) for r in db.execute('SELECT text AS query,reply,created AS date FROM messages WHERE user_id=? ORDER BY id', (user,))]
        limit = db.execute('SELECT monthly_limit FROM settings WHERE user_id=?', (user,)).fetchone()
    return {'operations': operations, 'goals': goals, 'messages': messages, 'limit': limit[0] if limit else 0}


def positive_amount(value):
    if isinstance(value, bool):
        raise ValueError('Неверная сумма')
    amount = float(value)
    if not math.isfinite(amount) or not 0 < amount <= 1e12:
        raise ValueError('Неверная сумма')
    return amount


def apply_action(user, action):
    kind = action.get('type', 'get')
    if kind == 'get':
        return
    if kind == 'operation':
        operation_kind = action.get('kind')
        category = str(action.get('category', '')).strip()[:80]
        if operation_kind not in ('income', 'expense') or not category:
            raise ValueError('Неверная операция')
        amount = positive_amount(action.get('amount'))
        with connect() as db:
            db.execute('INSERT INTO operations(user_id,kind,amount,category) VALUES (?,?,?,?)', (user, operation_kind, amount, category))
    elif kind == 'goal':
        name = str(action.get('name', '')).strip()[:60]
        if not name:
            raise ValueError('Укажи название')
        amount = positive_amount(action.get('amount'))
        with connect() as db:
            db.execute('INSERT INTO goals(user_id,name,amount) VALUES (?,?,?)', (user, name, amount))
    elif kind == 'progress':
        amount = positive_amount(action.get('amount'))
        if not add_goal_progress(user, int(action.get('id')), amount):
            raise ValueError('Цель не найдена')
    elif kind == 'limit':
        set_limit(user, positive_amount(action.get('amount')))
    elif kind == 'ask':
        query = str(action.get('query', '')).strip()[:200]
        if not query:
            raise ValueError('Введите вопрос')
        reply = assistant_reply(user, query)
        with connect() as db:
            db.execute('INSERT INTO messages(user_id,text,reply) VALUES (?,?,?)', (user, query, reply))
    elif kind == 'clear':
        with connect() as db:
            db.execute('DELETE FROM messages WHERE user_id=?', (user,))
    else:
        raise ValueError('Неизвестное действие')


@web.post('/api/sync')
def sync():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error='Неверный запрос'), 400
    user = telegram_user(payload.get('initData'))
    if user is None:
        return jsonify(error='Открой FinanceBot через кнопку в Telegram'), 401
    action = payload.get('action', {})
    if not isinstance(action, dict):
        return jsonify(error='Неверное действие'), 400
    try:
        apply_action(user, action)
    except (ValueError, TypeError, OverflowError) as exc:
        return jsonify(error=str(exc) or 'Неверные данные'), 400
    return jsonify(snapshot(user))


@web.get('/')
def index():
    return web.send_static_file('index.html')


if __name__ == '__main__':
    connect().close()
    if os.environ.get('BOT_TOKEN'):
        threading.Thread(target=poll, daemon=True).start()
    print('FinanceBot: http://localhost:8000', flush=True)
    web.run(host=os.environ.get('HOST', '127.0.0.1'), port=int(os.environ.get('PORT', '8000')), use_reloader=False)
