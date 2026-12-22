import uuid
import unittest
from pathlib import Path
import app


class FinanceTests(unittest.TestCase):
    def setUp(self):
        self.previous = app.DB
        self.test_db = Path(__file__).resolve().parent / (str(uuid.uuid4()) + '.db')
        app.DB = self.test_db
        app.connect().close()
        self.states = {}

    def tearDown(self):
        app.DB = self.previous
        self.test_db.unlink(missing_ok=True)

    def test_start(self):
        self.assertTrue(app.handle(1, '/start', self.states)[1])

    def test_income(self):
        for value in ['Добавить доход', '100000', 'Стипендия']:
            app.handle(1, value, self.states)
        self.assertIn('100 000', app.budget(1))

    def test_expense_and_balance(self):
        for value in ['Добавить доход', '10000', 'Работа', 'Добавить расход', '2500', 'Еда']:
            app.handle(1, value, self.states)
        self.assertIn('7 500', app.budget(1))

    def test_invalid_amount(self):
        app.handle(1, 'Добавить расход', self.states)
        self.assertIn('положительную', app.handle(1, '-5', self.states)[0])

    def test_goal(self):
        for value in ['Новая цель', 'Ноутбук', '300000']:
            app.handle(1, value, self.states)
        self.assertIn('Ноутбук', app.handle(1, 'мои цели', self.states)[0])

    def test_history_clear(self):
        app.handle(1, '/start', self.states)
        app.handle(1, 'Очистить историю', self.states)
        with app.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM messages').fetchone()[0], 0)

    def test_unknown(self):
        self.assertIn('Не понял', app.handle(1, 'неизвестно', self.states)[0])

    def test_separate_budgets(self):
        for value in ['Добавить доход', '1000', 'Работа']:
            app.handle(1, value, self.states)
        self.assertIn('Остаток: 0', app.budget(2))


if __name__ == '__main__':
    unittest.main()
