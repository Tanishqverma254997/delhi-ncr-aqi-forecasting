"""Look for original pre-v16 directory layout separately from /atmos/."""
from census import C, listing, month, dt, cf

def legacy(task):
    day, cycle = task
    stem = f"gfs.{day}/{cycle:02}/gfs.t{cycle:02}z.pgrb2.0p25.f"
    listing(f"{day}-{cycle}-legacy", {"list-type":2, "prefix":stem, "max-keys":100})

if __name__ == "__main__":
    days = [d for m in ("202101","202102","202103") for d in month(m) if d <= "20210322"]
    with cf.ThreadPoolExecutor(8) as pool:
        list(pool.map(legacy, [(d,h) for d in days for h in (12,6,0)]))
