import asyncio, sys
sys.path.insert(0, "src")
from umwi.fetch import Fetcher
HOSTS = {"tesco":"https://www.tesco.com","sainsburys":"https://www.sainsburys.co.uk","asda":"https://groceries.asda.com",
         "asda_www":"https://www.asda.com","morrisons":"https://groceries.morrisons.com","ocado":"https://www.ocado.com"}
async def main():
    f = Fetcher(20)
    rs = await asyncio.gather(*[f.get(k.split("_")[0], h+"/robots.txt", "txt") for k,h in HOSTS.items()])
    for (k,_), r in zip(HOSTS.items(), rs):
        open(f"out/robots_{k}.txt","w",encoding="utf-8").write(r.text)
        print(k, r.status, len(r.text), r.error or "")
    await f.close()
asyncio.run(main())
