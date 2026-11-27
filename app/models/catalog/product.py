import json
import io
import os
import re
import sqlite3
import warnings
from contextlib import closing
from urllib.parse import urlparse

from flask import current_app
from PIL import Image, UnidentifiedImageError
from werkzeug.utils import secure_filename

from app.models.shared import DB_PATH, DB_TYPE, _slugify, get_connection


MAX_PRODUCT_IMAGE_SIZE = 5 * 1024 * 1024
MAX_PRODUCT_IMAGE_PIXELS = 20_000_000
PRODUCT_IMAGE_MIME_TYPES = {
    'JPEG': 'image/jpeg',
    'PNG': 'image/png',
    'WEBP': 'image/webp',
}


def init_product_image_storage():
    if DB_TYPE in ('postgres', 'postgresql'):
        schema = '''
            CREATE TABLE IF NOT EXISTS product_images (
                id BIGSERIAL PRIMARY KEY,
                product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                filename VARCHAR(255) NOT NULL,
                mime_type VARCHAR(100) NOT NULL,
                file_size INTEGER NOT NULL,
                data BYTEA NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        '''
    elif DB_TYPE == 'mysql':
        schema = '''
            CREATE TABLE IF NOT EXISTS product_images (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,
                product_id INT NOT NULL,
                filename VARCHAR(255) NOT NULL,
                mime_type VARCHAR(100) NOT NULL,
                file_size INTEGER NOT NULL,
                data LONGBLOB NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
            ) ENGINE=InnoDB
        '''
    else:
        schema = '''
            CREATE TABLE IF NOT EXISTS product_images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                filename TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                data BLOB NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        '''

    with closing(get_connection()) as conn:
        conn.execute(schema)
        if DB_TYPE != 'mysql':
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_product_images_product_id ON product_images (product_id)'
            )
        conn.commit()


def init_hero_image_storage():
    if DB_TYPE in ('postgres', 'postgresql'):
        schema = '''
            CREATE TABLE IF NOT EXISTS hero_images (
                id BIGSERIAL PRIMARY KEY,
                filename VARCHAR(255) NOT NULL,
                mime_type VARCHAR(100) NOT NULL,
                file_size INTEGER NOT NULL,
                data BYTEA NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        '''
    elif DB_TYPE == 'mysql':
        schema = '''
            CREATE TABLE IF NOT EXISTS hero_images (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,
                filename VARCHAR(255) NOT NULL,
                mime_type VARCHAR(100) NOT NULL,
                file_size INTEGER NOT NULL,
                data LONGBLOB NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB
        '''
    else:
        schema = '''
            CREATE TABLE IF NOT EXISTS hero_images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                data BLOB NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        '''

    with closing(get_connection()) as conn:
        conn.execute(schema)
        conn.commit()


def prepare_product_image_upload(image_file, image_label='product image'):
    filename = secure_filename(image_file.filename or '')
    extension = os.path.splitext(filename)[1].lower()
    allowed_extensions = {
        '.jpg': 'JPEG',
        '.jpeg': 'JPEG',
        '.png': 'PNG',
        '.webp': 'WEBP',
    }
    if extension not in allowed_extensions:
        raise ValueError(f'Upload a JPG, JPEG, PNG, or WEBP {image_label}.')

    stream = image_file.stream
    stream.seek(0)
    data = stream.read(MAX_PRODUCT_IMAGE_SIZE + 1)
    stream.seek(0)
    if not data:
        raise ValueError('The selected image is empty.')
    if len(data) > MAX_PRODUCT_IMAGE_SIZE:
        raise ValueError(f'Each {image_label} must be 5 MB or smaller.')

    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(data))
            image_format = image.format
            if image_format != allowed_extensions[extension]:
                raise ValueError('The image file extension does not match its content.')
            if image.width * image.height > MAX_PRODUCT_IMAGE_PIXELS:
                raise ValueError('The image dimensions are too large.')
            image.verify()
            image = Image.open(io.BytesIO(data))
            image.load()
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError('The selected file is not a valid supported image.') from exc

    if not filename:
        filename = f'product-image.{extension.lstrip(".")}'
    mime_type = PRODUCT_IMAGE_MIME_TYPES[image_format]
    return {
        'filename': filename,
        'mime_type': mime_type,
        'file_size': len(data),
        'data': data,
    }


def save_prepared_product_image(image_data, product_id, conn):
    cursor = conn.execute(
        'INSERT INTO product_images (product_id, filename, mime_type, file_size, data) VALUES (?, ?, ?, ?, ?)',
        (
            product_id,
            image_data['filename'],
            image_data['mime_type'],
            image_data['file_size'],
            image_data['data'],
        ),
    )
    return f'/product-images/{cursor.lastrowid}'


def get_product_image(image_id):
    with closing(get_connection()) as conn:
        row = conn.execute(
            'SELECT filename, mime_type, file_size, data FROM product_images WHERE id = ?',
            (image_id,),
        ).fetchone()
    return row


def save_prepared_hero_image(image_data):
    with closing(get_connection()) as conn:
        cursor = conn.execute(
            'INSERT INTO hero_images (filename, mime_type, file_size, data) VALUES (?, ?, ?, ?)',
            (
                image_data['filename'],
                image_data['mime_type'],
                image_data['file_size'],
                image_data['data'],
            ),
        )
        conn.commit()
    return f'/hero-images/{cursor.lastrowid}'


def get_hero_image(image_id):
    with closing(get_connection()) as conn:
        row = conn.execute(
            'SELECT filename, mime_type, file_size, data FROM hero_images WHERE id = ?',
            (image_id,),
        ).fetchone()
    return row


def _get_product_image_urls(conn, product_ids):
    if not product_ids:
        return {}
    placeholders = ','.join('?' for _ in product_ids)
    rows = conn.execute(
        f'SELECT id, product_id FROM product_images WHERE product_id IN ({placeholders}) ORDER BY id DESC',
        tuple(product_ids),
    ).fetchall()
    image_urls = {}
    for row in rows:
        image_urls.setdefault(row['product_id'], []).append(f'/product-images/{row["id"]}')
    return image_urls


def _product_image_urls(image_value, stored_image_urls):
    urls = stored_image_urls + coerce_image_urls(image_value)
    return coerce_image_urls(urls)


def get_or_create_category(category_name, conn=None):
    name = (category_name or 'General').strip() or 'General'
    should_close = conn is None
    conn = conn or get_connection()
    row = conn.execute('SELECT id FROM categories WHERE name = ?', (name,)).fetchone()
    if row is not None:
        category_id = row['id']
        if should_close:
            conn.close()
        return category_id

    cursor = conn.execute(
        'INSERT INTO categories (name, slug) VALUES (?, ?)',
        (name, _slugify(name))
    )
    category_id = cursor.lastrowid
    if should_close:
        conn.commit()
        conn.close()
    return category_id


def get_all_categories():
    with closing(get_connection()) as conn:
        rows = conn.execute('SELECT name FROM categories ORDER BY name').fetchall()
    return [row['name'] for row in rows]


def coerce_image_urls(value):
    if value is None:
        return []

    if isinstance(value, (list, tuple)):
        values = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith('[') and text.endswith(']'):
            try:
                parsed = json.loads(text)
                values = parsed if isinstance(parsed, list) else [parsed]
            except (TypeError, ValueError):
                values = [text]
        else:
            values = re.split(r'[\n,;]+', text)
    else:
        values = [str(value)]

    urls = []
    for item in values:
        item_text = str(item).strip()
        if not item_text:
            continue
        if item_text.startswith('[') and item_text.endswith(']'):
            try:
                nested = json.loads(item_text)
                if isinstance(nested, list):
                    urls.extend(str(entry).strip() for entry in nested if str(entry).strip())
                    continue
            except (TypeError, ValueError):
                pass
        urls.append(item_text)

    seen = set()
    ordered = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            ordered.append(url)
    return ordered


def save_image_file_for_product(image_file, product_id, image_index=None):
    image_data = prepare_product_image_upload(image_file)
    with closing(get_connection()) as conn:
        image_url = save_prepared_product_image(image_data, product_id, conn)
        conn.commit()
    return image_url


def save_image_file_for_hero(image_file, hero_name):
    image_data = prepare_product_image_upload(image_file, image_label='Hero image')
    return save_prepared_hero_image(image_data)


def delete_uploaded_product_image(image_url):
    if not image_url:
        return

    parsed = urlparse(image_url)
    filename = parsed.path
    static_prefix = '/static/'
    if not filename.startswith(static_prefix):
        return

    filename = filename[len(static_prefix):]
    if not filename.startswith('images/uploads/'):
        return

    file_path = os.path.join(current_app.static_folder, filename.replace('/', os.sep))
    if os.path.exists(file_path):
        try:
            os.remove(file_path)
        except OSError:
            pass


def delete_uploaded_product_images(image_value):
    for image_url in coerce_image_urls(image_value):
        delete_uploaded_product_image(image_url)


def _coerce_quantity(value, default=1):
    try:
        quantity = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, quantity)


def _coerce_sale_percent(value, default=0):
    try:
        sale_percent = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(0, min(100, sale_percent))


def _format_price_display(value):
    try:
        normalized = float(value)
        return str(int(normalized)) if normalized.is_integer() else f"{normalized:.2f}"
    except (TypeError, ValueError):
        return str(value)


def _compute_sale_price(price_text, sale_percent):
    price_value = parse_price_value(price_text)
    sale_percent_value = _coerce_sale_percent(sale_percent)
    if sale_percent_value <= 0:
        return price_value
    discounted_price = round(price_value * max(0.0, 1.0 - sale_percent_value / 100.0), 2)
    return discounted_price


def save_product(name, price, currency, image, category, description, quantity=1, sale_percent=0):
    category_id = get_or_create_category(category)
    quantity_value = _coerce_quantity(quantity, default=1)
    sale_percent_value = _coerce_sale_percent(sale_percent, default=0)
    image_value = ','.join(coerce_image_urls(image))
    with closing(get_connection()) as conn:
        cursor = conn.execute(
            'INSERT INTO products (name, price, currency, image, category_id, description, quantity, sale_percent) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (name, price, currency, image_value, category_id, description, quantity_value, sale_percent_value)
        )
        conn.commit()
        product_id = cursor.lastrowid
    return product_id


def delete_product(product_id):
    with closing(get_connection()) as conn:
        row = conn.execute('SELECT image FROM products WHERE id = ?', (product_id,)).fetchone()
        if row is None:
            return

        try:
            conn.execute('DELETE FROM products WHERE id = ?', (product_id,))
            conn.commit()
        except sqlite3.IntegrityError:
            raise

    delete_uploaded_product_images(row['image'])


def parse_price_value(price_text):
    try:
        return float(str(price_text).replace('PKR', '').replace(',', '').split()[0])
    except (ValueError, IndexError):
        return 0.0


def get_all_products(page=None, per_page=20, randomize=False, category=None, price_range=None):
    category_filter = (category or '').strip()
    price_filter = (price_range or '').strip()

    with closing(get_connection()) as conn:
        order_clause = 'ORDER BY RANDOM()' if randomize else 'ORDER BY p.id'
        query = '''
            SELECT p.id, p.name, p.price, p.currency, p.image, c.name AS category, p.description, p.quantity,
                   COALESCE(p.sale_percent, 0) AS sale_percent,
                   COALESCE(rr.average_rating, 0) AS average_rating,
                   COALESCE(rr.review_count, 0) AS review_count
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            LEFT JOIN (
                SELECT product_id, AVG(rating) AS average_rating, COUNT(*) AS review_count
                FROM reviews
                GROUP BY product_id
            ) rr ON p.id = rr.product_id
        '''
        params = []
        filters = []

        if category_filter:
            filters.append('LOWER(c.name) = ?')
            params.append(category_filter.lower())

        if price_filter:
            if price_filter == 'under-1000':
                filters.append("CAST(REPLACE(REPLACE(p.price, 'PKR', ''), ',', '') AS REAL) < 1000")
            elif price_filter == '1000-5000':
                filters.append("CAST(REPLACE(REPLACE(p.price, 'PKR', ''), ',', '') AS REAL) BETWEEN 1000 AND 5000")
            elif price_filter == 'above-5000':
                filters.append("CAST(REPLACE(REPLACE(p.price, 'PKR', ''), ',', '') AS REAL) > 5000")

        if filters:
            query += ' WHERE ' + ' AND '.join(filters)

        query += f' {order_clause}'

        if page is not None:
            page = max(1, int(page))
            per_page = max(1, int(per_page))
            offset = (page - 1) * per_page
            query += ' LIMIT ? OFFSET ?'
            params.extend([per_page, offset])

        rows = conn.execute(query, tuple(params)).fetchall()
        stored_images = _get_product_image_urls(conn, [row['id'] for row in rows])

    return [
        {
            'id': row['id'],
            'name': row['name'],
            'price': row['price'],
            'currency': row['currency'],
            'image': (_product_image_urls(row['image'], stored_images.get(row['id'], [])) or [''])[0],
            'images': _product_image_urls(row['image'], stored_images.get(row['id'], [])),
            'category': row['category'] or 'General',
            'description': row['description'],
            'quantity': _coerce_quantity(row['quantity'], default=1),
            'sale_percent': _coerce_sale_percent(row['sale_percent'], default=0),
            'sale_price': _compute_sale_price(row['price'], row['sale_percent']),
            'sale_price_display': _format_price_display(_compute_sale_price(row['price'], row['sale_percent'])),
            'average_rating': float(row['average_rating'] or 0),
            'review_count': int(row['review_count'] or 0),
        }
        for row in rows
    ]


def get_product(product_id):
    with closing(get_connection()) as conn:
        row = conn.execute(
            '''
            SELECT p.id, p.name, p.price, p.currency, p.image, c.name AS category, p.description, p.quantity,
                   COALESCE(p.sale_percent, 0) AS sale_percent
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            WHERE p.id = ?
            ''',
            (product_id,),
        ).fetchone()
        stored_images = _get_product_image_urls(conn, [product_id])

    if row is None:
        return None

    images = _product_image_urls(row['image'], stored_images.get(product_id, []))
    sale_percent = _coerce_sale_percent(row['sale_percent'], default=0)
    sale_price = _compute_sale_price(row['price'], sale_percent)

    return {
        'id': row['id'],
        'name': row['name'],
        'price': row['price'],
        'currency': row['currency'],
        'image': images[0] if images else '',
        'images': images,
        'category': row['category'] or 'General',
        'description': row['description'],
        'quantity': _coerce_quantity(row['quantity'], default=1),
        'sale_percent': sale_percent,
        'sale_price': sale_price,
        'sale_price_display': _format_price_display(sale_price),
    }


def get_reviews_for_product(product_id):
    with closing(get_connection()) as conn:
        rows = conn.execute(
            '''
            SELECT id, reviewer_name, rating, comment, created_at
            FROM reviews
            WHERE product_id = ?
            ORDER BY created_at DESC
            ''',
            (product_id,)
        ).fetchall()
    return [
        {
            'id': row['id'],
            'reviewer_name': row['reviewer_name'] or 'Anonymous',
            'rating': int(row['rating']),
            'comment': row['comment'],
            'created_at': row['created_at'],
        }
        for row in rows
    ]


def save_product_review(product_id, reviewer_name, rating, comment):
    reviewer_name = (reviewer_name or '').strip() or 'Anonymous'
    try:
        rating_value = max(1, min(5, int(rating)))
    except (TypeError, ValueError):
        rating_value = 5
    comment_text = (comment or '').strip()
    with closing(get_connection()) as conn:
        conn.execute(
            'INSERT INTO reviews (product_id, reviewer_name, rating, comment) VALUES (?, ?, ?, ?)',
            (product_id, reviewer_name, rating_value, comment_text),
        )
        conn.commit()


def get_products_by_ids(product_ids):
    product_ids = [int(pid) for pid in product_ids if pid is not None]
    if not product_ids:
        return {}

    placeholders = ','.join('?' for _ in product_ids)
    with closing(get_connection()) as conn:
        rows = conn.execute(
            f'''
            SELECT p.id, p.name, p.price, p.currency, p.image, c.name AS category, p.description, p.quantity,
                   COALESCE(p.sale_percent, 0) AS sale_percent
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            WHERE p.id IN ({placeholders})
            ORDER BY p.id
            ''',
            tuple(product_ids),
        ).fetchall()
        stored_images = _get_product_image_urls(conn, [row['id'] for row in rows])

    return {
        row['id']: {
            'id': row['id'],
            'name': row['name'],
            'price': row['price'],
            'currency': row['currency'],
            'image': (_product_image_urls(row['image'], stored_images.get(row['id'], [])) or [''])[0],
            'images': _product_image_urls(row['image'], stored_images.get(row['id'], [])),
            'category': row['category'] or 'General',
            'description': row['description'],
            'quantity': _coerce_quantity(row['quantity'], default=1),
            'sale_percent': _coerce_sale_percent(row['sale_percent'], default=0),
            'sale_price': _compute_sale_price(row['price'], row['sale_percent']),
            'sale_price_display': _format_price_display(_compute_sale_price(row['price'], row['sale_percent'])),
        }
        for row in rows
    }


def search_products(query, page=None, per_page=20):
    query = (query or '').strip()
    if not query:
        return []

    page = 1 if page is None else max(1, int(page))
    per_page = max(1, int(per_page))
    offset = (page - 1) * per_page
    wildcard = f'%{query.lower()}%'

    with closing(get_connection()) as conn:
        rows = conn.execute(
            '''
            SELECT p.id, p.name, p.price, p.currency, p.image, c.name AS category, p.description, p.quantity,
                   COALESCE(p.sale_percent, 0) AS sale_percent
            FROM products p
            LEFT JOIN categories c ON p.category_id = c.id
            WHERE LOWER(p.name) LIKE ? OR LOWER(c.name) LIKE ?
            ORDER BY p.id
            LIMIT ? OFFSET ?
            ''',
            (wildcard, wildcard, per_page, offset),
        ).fetchall()
        stored_images = _get_product_image_urls(conn, [row['id'] for row in rows])

    return [
        {
            'id': row['id'],
            'name': row['name'],
            'price': row['price'],
            'currency': row['currency'],
            'image': (_product_image_urls(row['image'], stored_images.get(row['id'], [])) or [''])[0],
            'images': _product_image_urls(row['image'], stored_images.get(row['id'], [])),
            'category': row['category'] or 'General',
            'description': row['description'],
            'quantity': _coerce_quantity(row['quantity'], default=1),
            'sale_percent': _coerce_sale_percent(row['sale_percent'], default=0),
            'sale_price': _compute_sale_price(row['price'], row['sale_percent']),
            'sale_price_display': _format_price_display(_compute_sale_price(row['price'], row['sale_percent'])),
        }
        for row in rows
    ]


def get_all_product_ids():
    with closing(get_connection()) as conn:
        rows = conn.execute('SELECT id FROM products ORDER BY id').fetchall()
    return [row['id'] for row in rows]


__all__ = [
    'DB_PATH',
    'MAX_PRODUCT_IMAGE_SIZE',
    'get_or_create_category',
    'get_hero_image',
    'get_product_image',
    'init_hero_image_storage',
    'init_product_image_storage',
    'prepare_product_image_upload',
    'save_prepared_product_image',
    'save_image_file_for_product',
    'save_image_file_for_hero',
    'delete_uploaded_product_image',
    'save_product',
    'delete_product',
    'parse_price_value',
    'get_all_products',
    'get_product',
    'get_reviews_for_product',
    'save_product_review',
    'get_products_by_ids',
    'search_products',
    'get_all_product_ids',
]

