"""Seed verified holding snapshots into TEST DB only.

Sources recorded 22 Dec 2026: IDX lots/avg + EOD 21 Dec 2026 closes;
AMDY shares/avg/cost + EOD 18 Dec 2026 close + $0.89 distributions
received. BEEF/BNBR last price MISSING. Refuses non-TEST database.
"""
import os, sys
from datetime import date, datetime
sys.path.insert(0, os.getcwd())
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from app.models.domain import StockHoldingSnapshot
url = os.environ.get("DATABASE_URL", "")
if os.getenv("POCKET_LEDGER_ENV") != "test" or "pocket-ledger-telegram-test.db" not in url:
    raise SystemExit("Refusing: DEVTEST database only")
rows = [
 ("ANDA","IDX","IDR",500,189,None,288,date(2026,12,21),None,"5 lot avg Rp189; EOD 21 Dec 2026 Rp288"),
 ("CDIA","IDX","IDR",3500,837.43,None,338,date(2026,12,21),None,"35 lot avg Rp837,43; EOD 21 Dec 2026 Rp338"),
 ("KOTA","IDX","IDR",11600,71.13,None,59,date(2026,12,21),None,"116 lot avg Rp71,13; EOD 21 Dec 2026 Rp59"),
 ("KREN","IDX","IDR",11500,18.53,None,10,date(2026,12,21),None,"115 lot avg Rp18,53; EOD 21 Dec 2026 Rp10"),
 ("BEEF","IDX","IDR",21,142.98,None,None,None,None,"21 shares avg Rp142,98; last price MISSING"),
 ("BNBR","IDX","IDR",3,77.49,None,None,None,None,"3 shares avg Rp77,49; last price MISSING"),
 ("AMDY","US","USD",1.414987226,35.22,49.99,37.71,date(2026,12,18),0.89,"1,414987226 shares avg $35,22 cost $49,99; EOD 18 Dec 2026 $37,71; distributions received $0,89"),
]
factory = sessionmaker(bind=create_engine(url), expire_on_commit=False)
with factory.begin() as db:
    for ticker,market,currency,qty,avg,cost,last,pdate,div,note in rows:
        row = db.scalar(select(StockHoldingSnapshot).where(StockHoldingSnapshot.ticker==ticker, StockHoldingSnapshot.market==market))
        if row is None:
            row = StockHoldingSnapshot(ticker=ticker, market=market); db.add(row)
        row.currency=currency; row.quantity=qty; row.avg_cost=avg; row.cost_basis=cost
        row.last_price=last; row.price_date=pdate; row.dividend_received=div
        row.source_note=note; row.updated_at=datetime.now()
print(f"seeded {len(rows)} verified holding snapshots (TEST only)")
