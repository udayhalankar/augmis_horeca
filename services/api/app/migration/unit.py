class Unit:
    """Preserve service validation/audits while the import owns the atomic commit."""
    def __init__(self,db):self.db=db
    def __getattr__(self,name):return getattr(self.db,name)
    def commit(self):self.db.flush()
