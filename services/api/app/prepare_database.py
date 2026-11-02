"""Create only the named application/test databases when absent; never drop data."""
from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import ROOT, get_settings


def main():
    settings = get_settings()
    config = dotenv_values(ROOT / '.env', encoding='utf-8-sig')
    urls = [make_url(settings.database_url), make_url(config['TEST_DATABASE_URL'])]
    if not urls[1].database.endswith('_test'):
        raise SystemExit('The test database name must end in _test.')
    for url in urls:
        if not url.database or url.database in {'postgres', 'template0', 'template1'}:
            raise SystemExit('Choose a dedicated application database.')
        admin = create_engine(url.set(database='postgres'), isolation_level='AUTOCOMMIT')
        with admin.connect() as connection:
            exists = connection.execute(text('SELECT 1 FROM pg_database WHERE datname=:name'), {'name': url.database}).scalar()
            if not exists:
                name = admin.dialect.identifier_preparer.quote_identifier(url.database)
                connection.execute(text(f'CREATE DATABASE {name}'))
                print(f'Created database {url.database}.')
            else:
                print(f'Database {url.database} already exists; preserved.')
        admin.dispose()
    app = create_engine(urls[0])
    with app.connect() as connection:
        tables = connection.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).scalars().all()
        print('Application schema tables:', ', '.join(tables) if tables else '(empty)')
    app.dispose()


if __name__ == '__main__':
    main()
