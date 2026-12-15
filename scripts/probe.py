"""Probe: fetch given (retailer, url, kind) and save decompressed copy to scratch for inspection."""
import asyncio, sys, json
sys.path.insert(0, "src")
from umwi.fetch import Fetcher
async def main(pairs, outdir):
    f = Fetcher(20)
    rs = await asyncio.gather(*[f.get(r, u, k) for r,u,k in pairs])
    for i,((r,u,k),res) in enumerate(zip(pairs,rs)):
        p = f"{outdir}/{r}_{i}.{k}"
        open(p,"w",encoding="utf-8").write(res.text)
        print(r, res.status, len(res.text), "cache" if res.from_cache else "", (res.error or "")[:120], p)
    await f.close()
pairs = [tuple(l.split("\t")) for l in open(sys.argv[1]).read().strip().splitlines()]
asyncio.run(main(pairs, sys.argv[2]))
