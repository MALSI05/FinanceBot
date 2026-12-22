import unittest
from unittest.mock import patch
import app


class WebTests(unittest.TestCase):
    def test_home(self):
        with app.web.test_client() as client:
            response = client.get('/')
            try:
                self.assertEqual(response.status_code, 200)
                self.assertIn('FinanceBot', response.get_data(as_text=True))
            finally:
                response.close()

    def test_assets(self):
        with app.web.test_client() as client:
            for path in ['/app.js', '/style.css']:
                with self.subTest(path=path):
                    response = client.get(path)
                    try:
                        self.assertEqual(response.status_code, 200)
                    finally:
                        response.close()

    def test_bot_buttons(self):
        markup = app.keyboard().to_dict()
        self.assertIn('Добавить доход', str(markup))
        self.assertIn('Добавить расход', str(markup))
        with patch.dict('os.environ', {'MINI_APP_URL':'https://example.com'}):
            self.assertIn('web_app', app.mini_keyboard().to_dict()['inline_keyboard'][0][0])


if __name__ == '__main__':
    unittest.main()
