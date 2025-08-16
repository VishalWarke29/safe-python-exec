import json
import unittest
from app.server import app

class TestScriptExecution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.testing = True
        cls.client = app.test_client()

    def test_valid_script(self):
        """Test successful script execution"""
        script = '''
def main():
    return {"message": "Hello", "value": 42}
'''
        response = self.client.post(
            '/execute',
            json={'script': script}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['result'], {'message': 'Hello', 'value': 42})

    def test_script_with_output(self):
        """Test script with printed output"""
        script = '''
def main():
    print("Debug info")
    return {"status": "ok"}
'''
        response = self.client.post(
            '/execute',
            json={'script': script}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['stdout'].strip(), "Debug info")

    def test_missing_main(self):
        """Test script without main() function"""
        response = self.client.post(
            '/execute',
            json={'script': 'x = 1'}
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("must contain a top-level main() function", response.json['error'])

    def test_blocked_keyword(self):
        """Test script with blocked keywords"""
        for keyword in ['__import__', 'os.system', 'open']:
            with self.subTest(keyword=keyword):
                response = self.client.post(
                    '/execute',
                    json={'script': f'def main():\n    {keyword}("danger")'}
                )
                self.assertEqual(response.status_code, 422)

    def test_invalid_return(self):
        """Test script with non-JSON return"""
        script = '''
def main():
    return object()
'''
        response = self.client.post(
            '/execute',
            json={'script': script}
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("Invalid return value", response.json['error'])

if __name__ == '__main__':
    unittest.main()