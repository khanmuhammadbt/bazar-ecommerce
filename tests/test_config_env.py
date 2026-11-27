import tempfile
import unittest
from pathlib import Path

from app.config import ensure_env_defaults


class ConfigEnvTests(unittest.TestCase):
    def test_preserves_existing_values_and_appends_missing_defaults(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            env_path = Path(temp_dir) / '.env'
            env_path.write_text('ADMIN_PASSWORD=existing-password\nDB_TYPE=MySQL\n', encoding='utf-8')

            missing = ensure_env_defaults(env_path)

            content = env_path.read_text(encoding='utf-8')
            self.assertIn('ADMIN_PASSWORD=existing-password', content)
            self.assertIn('DB_TYPE=MySQL', content)
            self.assertIn('SECRET_KEY=', content)
            self.assertIn('LOGIN_MAX_ATTEMPTS=5', content)
            self.assertNotIn('ADMIN_PASSWORD', missing)
            self.assertNotIn('DB_TYPE', missing)


if __name__ == '__main__':
    unittest.main()
