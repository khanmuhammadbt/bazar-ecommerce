import unittest
from unittest.mock import Mock

from app.models.shared.database import CompatConnection


class PostgresCompatTests(unittest.TestCase):
    def test_binary_insert_uses_parameterized_sql_and_exposes_generated_id(self):
        raw_connection = Mock()
        raw_cursor = Mock()
        raw_cursor.fetchone.return_value = {'id': 42}
        raw_connection.execute.return_value = raw_cursor
        connection = CompatConnection(raw_connection, 'postgres')
        image_bytes = b'\x89PNG\r\n\x1a\n'

        cursor = connection.execute(
            'INSERT INTO product_images (product_id, data) VALUES (?, ?)',
            (7, image_bytes),
        )

        raw_connection.execute.assert_called_once_with(
            'INSERT INTO product_images (product_id, data) VALUES (%s, %s) RETURNING id',
            (7, image_bytes),
        )
        self.assertEqual(cursor.lastrowid, 42)

    def test_hero_image_insert_returns_generated_id(self):
        raw_connection = Mock()
        raw_cursor = Mock()
        raw_cursor.fetchone.return_value = {'id': 42}
        raw_connection.execute.return_value = raw_cursor
        connection = CompatConnection(raw_connection, 'postgres')

        cursor = connection.execute(
            'INSERT INTO hero_images (filename, data) VALUES (?, ?)',
            ('hero.png', b'image-bytes'),
        )

        raw_connection.execute.assert_called_once_with(
            'INSERT INTO hero_images (filename, data) VALUES (%s, %s) RETURNING id',
            ('hero.png', b'image-bytes'),
        )
        self.assertEqual(cursor.lastrowid, 42)

    def test_ignore_insert_uses_postgres_conflict_syntax(self):
        raw_connection = Mock()
        raw_cursor = Mock()
        raw_connection.execute.return_value = raw_cursor
        connection = CompatConnection(raw_connection, 'postgres')

        connection.execute(
            'INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)',
            ('delivery_charge', '250'),
        )

        raw_connection.execute.assert_called_once_with(
            'INSERT INTO settings (key, value) VALUES (%s, %s) ON CONFLICT DO NOTHING',
            ('delivery_charge', '250'),
        )


if __name__ == '__main__':
    unittest.main()
