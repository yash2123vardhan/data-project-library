"""Make sample/orders.csv: 1,000 made-up orders with faults planted on purpose."""
from pathlib import Path

import numpy as np
import pandas as pd

rng = np.random.default_rng(7)
n = 1000
df = pd.DataFrame({
    "order_id": np.arange(1, n + 1),
    "order_date": pd.date_range("2026-01-01", periods=n, freq="6h").strftime("%Y-%m-%d"),
    "city": rng.choice(["Chicago", "Dallas", "Boston", "Denver"], n),
    "amount": rng.normal(60, 12, n).round(2).astype(object),
    "status": rng.choice(["paid", "shipped", "returned"], n, p=[0.3, 0.6, 0.1]),
    "currency": "USD",
})
df.loc[10:59, "city"] = None                       # 50 missing
df.loc[100:104, "amount"] = "n/a?"                 # 5 text values in a number column
df.loc[200:202, "amount"] = [9000, 8500, -400]     # 3 extreme values
df.loc[300:319, "status"] = " paid"                # 20 with a stray space
df.loc[400:403, "order_date"] = "2026-13-45"       # 4 impossible dates
df = pd.concat([df, df.iloc[500:506]])             # 6 repeated rows
out = Path(__file__).parent / "sample" / "orders.csv"
df.to_csv(out, index=False)
print(f"Saved {out.name}: {len(df)} rows")
