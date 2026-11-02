"""Statement-backed reconciliation; bank execution is outside this application."""
from decimal import Decimal as D
from sqlalchemy import select,func
from app.core.security import fail
from app.masters.service import check_version
from . import models as m,posting as f,service as v

def matches(db,line):
    return list(db.scalars(select(m.Reconciliation).where(m.Reconciliation.company_id==line.company_id,m.Reconciliation.bank_line_id==line.id,m.Reconciliation.is_active)))

def import_statement(db,data,user):
    account=f.bank(db,data.bank_account_id,user)
    if account.kind!='bank':fail(422,'bank_required','Import a statement for a bank account.')
    f.period(db,user,data.starts_on);f.period(db,user,data.ends_on)
    if data.ends_on<data.starts_on:fail(422,'statement_dates','The end date must follow the start date.')
    if len({r.transaction_reference.casefold() for r in data.lines})!=len(data.lines):fail(422,'duplicate_statement_line','Bank transaction references must be unique.')
    if data.lines and db.scalar(select(m.BankLine.id).where(m.BankLine.company_id==user.company_id,m.BankLine.bank_account_id==account.id,func.lower(m.BankLine.transaction_reference).in_([r.transaction_reference.lower() for r in data.lines]))):fail(409,'duplicate_bank_transaction','A bank transaction reference is already imported for this account.')
    for r in data.lines:
        f.exact(db,user,r.amount)
        if not r.amount or not data.starts_on<=r.booked_on<=data.ends_on:fail(422,'statement_line','Every nonzero bank line must fall inside the statement period.')
    f.exact(db,user,data.opening_balance);f.exact(db,user,data.closing_balance)
    if data.opening_balance+sum((r.amount for r in data.lines),f.ZERO)!=data.closing_balance:fail(422,'statement_balance','Opening balance plus bank transactions must equal closing balance.')
    overlap=db.scalar(select(m.Statement.id).where(m.Statement.company_id==user.company_id,m.Statement.bank_account_id==account.id,m.Statement.starts_on<=data.ends_on,m.Statement.ends_on>=data.starts_on))
    if overlap:fail(409,'statement_overlap','A statement already covers part of this period.')
    prior=db.scalar(select(m.Statement).where(m.Statement.company_id==user.company_id,m.Statement.bank_account_id==account.id,m.Statement.ends_on<data.starts_on).order_by(m.Statement.ends_on.desc()))
    if prior and (prior.status!='closed' or prior.closing_balance!=data.opening_balance or (data.starts_on-prior.ends_on).days!=1):fail(409,'statement_continuity','Close the preceding statement and use its closing balance for the next consecutive period.')
    row=m.Statement(company_id=user.company_id,bank_account_id=account.id,starts_on=data.starts_on,ends_on=data.ends_on,opening_balance=data.opening_balance,closing_balance=data.closing_balance,reference=data.reference,created_by=user.id)
    db.add(row);db.flush()
    for line in data.lines:db.add(m.BankLine(company_id=user.company_id,statement_id=row.id,bank_account_id=account.id,**line.model_dump()))
    db.flush();f.event(db,user,'bank.statement_imported',data={'statement_id':row.id,'reference':row.reference});return output(db,row,user)

def match(db,data,user):
    line=f.own(db,m.BankLine,data.bank_line_id,user);statement=f.own(db,m.Statement,line.statement_id,user)
    if statement.status!='open' or matches(db,line):fail(409,'bank_line_matched','Use an unmatched line in an open statement.')
    if len(set(data.entry_ids))!=len(data.entry_ids):fail(422,'duplicate_book_line','Choose each book entry once.')
    entries=[f.own(db,m.Entry,i,user) for i in data.entry_ids]
    for e in entries:
        journal=f.own(db,m.Journal,e.journal_id,user)
        if e.account_code!='BANK' or not e.reconcilable or e.bank_account_id!=line.bank_account_id or journal.posted_on>statement.ends_on:fail(422,'bank_match_scope','Select bank entries from this account dated no later than the statement end.')
        if db.scalar(select(m.Reconciliation.id).where(m.Reconciliation.entry_id==e.id,m.Reconciliation.company_id==user.company_id,m.Reconciliation.is_active)):fail(409,'book_line_matched','A selected book entry is already reconciled.')
    if sum((e.debit-e.credit for e in entries),f.ZERO)!=line.amount:fail(422,'bank_match_amount','Selected book amounts must exactly equal the signed bank transaction.')
    for e in entries:db.add(m.Reconciliation(company_id=user.company_id,bank_line_id=line.id,entry_id=e.id,actor_id=user.id,reference=data.reference))
    statement.version+=1;db.flush();f.event(db,user,'bank.matched',data={'bank_line_id':line.id,'entry_ids':data.entry_ids,'reference':data.reference});return output(db,statement,user)

def unmatch(db,ident,data,user):
    line=f.own(db,m.BankLine,ident,user);statement=f.own(db,m.Statement,line.statement_id,user)
    check_version(statement,data.version)
    if statement.status!='open':fail(409,'bank_period_closed','A closed reconciliation cannot be changed.')
    rows=matches(db,line)
    if not rows:fail(409,'bank_line_unmatched','This bank line is already unmatched.')
    for row in rows:row.is_active=False
    statement.version+=1;db.flush();f.event(db,user,'bank.unmatched',data={'bank_line_id':line.id,'reference':data.reference});return output(db,statement,user)

def output(db,row,user):
    lines=list(db.scalars(select(m.BankLine).where(m.BankLine.company_id==user.company_id,m.BankLine.statement_id==row.id).order_by(m.BankLine.booked_on,m.BankLine.id)))
    book=f.balance(db,user,'BANK',row.bank_account_id,as_of=row.ends_on)
    unmatched=list(db.scalars(select(m.Entry).join(m.Journal,m.Entry.journal_id==m.Journal.id).where(m.Entry.company_id==user.company_id,m.Entry.bank_account_id==row.bank_account_id,m.Entry.reconcilable,m.Journal.posted_on<=row.ends_on,~select(m.Reconciliation.id).where(m.Reconciliation.entry_id==m.Entry.id,m.Reconciliation.is_active).exists())))
    outstanding=sum((e.debit-e.credit for e in unmatched),f.ZERO)
    return f.c.encode({k:getattr(row,k) for k in ('id','bank_account_id','starts_on','ends_on','opening_balance','closing_balance','reference','status','version','created_by','reviewed_by')}|{'book_balance':book,'outstanding_book_movements':outstanding,'adjusted_bank_balance':row.closing_balance+outstanding,'difference':book-row.closing_balance-outstanding,'lines':[{'id':l.id,'booked_on':l.booked_on,'reference':l.transaction_reference,'amount':l.amount,'matches':[r.entry_id for r in matches(db,l)]} for l in lines]})

def close(db,ident,data,user):
    row=f.own(db,m.Statement,ident,user);check_version(row,data.version)
    if row.status!='open' or row.created_by==user.id:fail(409,'bank_close_reviewer','An independent reviewer must close this open reconciliation.')
    report=output(db,row,user)
    if D(report['difference']) or any(not l['matches'] for l in report['lines']):fail(409,'bank_unreconciled','Match every bank line and resolve the adjusted balance difference before closing.')
    row.status='closed';row.reviewed_by=user.id;row.version+=1;f.event(db,user,'bank.closed',data={'statement_id':row.id,'reference':data.reference,'balances':report});return output(db,row,user)

def charge(db,data,user):
    line=f.own(db,m.BankLine,data.bank_line_id,user);statement=f.own(db,m.Statement,line.statement_id,user)
    if statement.status!='open' or matches(db,line):fail(409,'bank_line_matched','Use an unmatched line from an open statement.')
    if db.scalar(select(m.Document.id).where(m.Document.company_id==user.company_id,m.Document.source_id==line.id,m.Document.kind.in_(['bank_charge','bank_interest']),m.Document.status!='rejected')):fail(409,'bank_charge_exists','A charge/interest request already exists for this bank line.')
    row=f.new(db,user,'bank_charge' if line.amount<0 else 'bank_interest',day=line.booked_on,bank_account_id=line.bank_account_id,amount=abs(line.amount),net=abs(line.amount),reference=data.reference,note=data.note or '',source_key='bank-charge:'+str(line.id)+':'+str(data.command_id),source_id=line.id,source_kind='bank_statement',data={'bank_line_id':str(line.id)})
    f.event(db,user,'bank.charge_pending',row);return f.output(db,row,user)

def transfer(db,data,user):
    f.period(db,user,data.posted_on);f.bank(db,data.source_account_id,user);f.bank(db,data.target_account_id,user);f.exact(db,user,data.amount)
    if data.source_account_id==data.target_account_id:fail(422,'transfer_accounts','Choose two different accounts.')
    row=f.new(db,user,'transfer',day=data.posted_on,amount=data.amount,net=data.amount,bank_account_id=data.source_account_id,reference=data.reference,note=data.note or '',data={'target_account_id':str(data.target_account_id)})
    f.event(db,user,'transfer.pending',row);return f.output(db,row,user)

def assign(db,data,user):
    source=f.own(db,m.Document,data.document_id,user);f.bank(db,data.bank_account_id,user)
    if source.kind not in ('payment','receipt','freight_expense') or source.status!='posted' or source.bank_account_id:fail(409,'settlement_mapping','Choose an unassigned posted receipt/payment.')
    if db.scalar(select(m.Document.id).where(m.Document.company_id==user.company_id,m.Document.parent_id==source.id,m.Document.kind=='bank_assignment',m.Document.status.in_(['posted','pending_approval']))):fail(409,'settlement_assigned','This settlement already has a bank assignment.')
    row=f.new(db,user,'bank_assignment',amount=source.amount,net=source.amount,parent_id=source.id,bank_account_id=data.bank_account_id,reference=data.reference,note=data.note or '',data={'direction':'receipt' if source.kind=='receipt' else 'payment'})
    f.event(db,user,'settlement.assignment_pending',row);return f.output(db,row,user)
