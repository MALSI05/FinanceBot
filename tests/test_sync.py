import uuid
import unittest
from pathlib import Path
from unittest.mock import patch
import app


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.original = app.DB
        self.test_db = Path(__file__).resolve().parent / (str(uuid.uuid4()) + '.db')
        app.DB = self.test_db
        app.connect().close()
        self.client = app.web.test_client()

    def tearDown(self):
        app.DB = self.original
        self.test_db.unlink(missing_ok=True)

    def post(self, action, user=123):
        with patch.object(app, 'telegram_user', return_value=user):
            return self.client.post('/api/sync', json={'initData': 'test', 'action': action})

    def test_bot_to_app(self):
        state = {}
        for message in ['Добавить доход', '10000', 'Стипендия', 'Новая цель', 'Ноутбук', '20000']:
            app.handle(123, message, state)
        data = self.post({'type':'get'}).get_json()
        self.assertEqual(data['operations'][0]['amount'], 10000)
        self.assertEqual(data['goals'][0]['name'], 'Ноутбук')

    def test_app_to_bot(self):
        self.post({'type':'operation','kind':'expense','amount':2500,'category':'Еда'})
        self.post({'type':'goal','name':'Книга','amount':5000})
        goal = self.post({'type':'get'}).get_json()['goals'][0]
        self.post({'type':'progress','id':goal['id'],'amount':100})
        self.post({'type':'limit','amount':7000})
        self.assertIn('2 500', app.budget(123))
        self.assertEqual(app.snapshot(123)['goals'][0]['saved'], 100)
        self.assertEqual(app.snapshot(123)['limit'], 7000)
        self.assertEqual(app.snapshot(456)['operations'], [])
        self.assertEqual(self.post({'type':'progress','id':goal['id'],'amount':1}, 456).status_code, 400)

    def test_messages_and_invalid_input(self):
        self.post({'type':'ask','query':'Баланс'})
        self.assertIn('Доходы', app.snapshot(123)['messages'][0]['reply'])
        self.assertEqual(self.post({'type':'operation','kind':'income','amount':-1,'category':'Работа'}).status_code, 400)
        self.assertEqual(self.post({'type':'get'}, None).status_code, 401)
        self.post({'type':'clear'})
        self.assertEqual(app.snapshot(123)['messages'], [])
