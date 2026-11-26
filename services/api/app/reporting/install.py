"""Refresh project built-in permission definitions without changing business masters."""
from app.db.session import SessionLocal
from app.seed import seed_roles

def main():
    with SessionLocal() as db:
        seed_roles(db)
        db.commit()
    print('Reporting permissions are installed. Business records, custom roles and passwords were preserved.')

if __name__=='__main__':main()
