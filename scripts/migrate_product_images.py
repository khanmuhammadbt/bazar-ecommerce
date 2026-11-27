import argparse
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app.models.catalog import (  # noqa: E402
    coerce_image_urls,
    init_product_image_storage,
    prepare_product_image_upload,
    save_prepared_product_image,
)
from app.models.shared import DB_TYPE, get_connection  # noqa: E402


UPLOAD_DIRECTORY = PROJECT_ROOT / 'app' / 'static' / 'images' / 'uploads'
LOCAL_UPLOAD_URL_PREFIX = '/static/images/uploads/'


def _local_upload_path(image_url):
    path = urlparse(image_url).path
    if not path.startswith(LOCAL_UPLOAD_URL_PREFIX):
        return None

    filename = Path(path).name
    if not filename or filename in ('.', '..'):
        return None
    candidate = (UPLOAD_DIRECTORY / filename).resolve()
    if candidate.parent != UPLOAD_DIRECTORY.resolve():
        return None
    return candidate


def migrate_product_images(apply_changes=False):
    if DB_TYPE not in ('postgres', 'postgresql'):
        raise RuntimeError('Set DB_TYPE=PostgreSQL before migrating local product images.')

    init_product_image_storage()
    migrated = 0
    skipped = 0
    missing = 0

    with get_connection() as conn:
        products = conn.execute('SELECT id, image FROM products ORDER BY id').fetchall()
        for product in products:
            image_urls = coerce_image_urls(product['image'])
            updated_urls = []
            changed = False

            for image_url in image_urls:
                path = _local_upload_path(image_url)
                if path is None:
                    updated_urls.append(image_url)
                    continue
                if not path.is_file():
                    print(f"Missing local image for product {product['id']}: {path.name}")
                    updated_urls.append(image_url)
                    missing += 1
                    continue

                existing = conn.execute(
                    'SELECT id FROM product_images WHERE product_id = ? AND filename = ? ORDER BY id LIMIT 1',
                    (product['id'], path.name),
                ).fetchone()
                if existing is not None:
                    updated_urls.append(f"/product-images/{existing['id']}")
                    changed = True
                    skipped += 1
                    continue

                try:
                    with path.open('rb') as image_stream:
                        image_data = prepare_product_image_upload(
                            SimpleNamespace(filename=path.name, stream=image_stream)
                        )
                except (OSError, ValueError) as exc:
                    print(f"Skipped invalid local image for product {product['id']} ({path.name}): {exc}")
                    updated_urls.append(image_url)
                    skipped += 1
                    continue

                if apply_changes:
                    new_url = save_prepared_product_image(image_data, product['id'], conn)
                else:
                    new_url = image_url
                updated_urls.append(new_url)
                changed = apply_changes or changed
                migrated += 1

            if apply_changes and changed:
                conn.execute(
                    'UPDATE products SET image = ? WHERE id = ?',
                    (','.join(updated_urls), product['id']),
                )

        if apply_changes:
            conn.commit()
        else:
            conn.rollback()

    mode = 'Migrated' if apply_changes else 'Would migrate'
    print(f'{mode} {migrated} image(s); skipped {skipped}; missing {missing}.')
    if not apply_changes:
        print('No image data or product URLs were changed. Re-run with --apply to import.')


def main():
    parser = argparse.ArgumentParser(description='Import existing local product images into PostgreSQL.')
    parser.add_argument(
        '--apply',
        action='store_true',
        help='Write image bytes to PostgreSQL and replace local URLs with database image URLs.',
    )
    args = parser.parse_args()
    migrate_product_images(apply_changes=args.apply)


if __name__ == '__main__':
    main()
