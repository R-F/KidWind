"""Exercise real LAN HTTP and WebSockets against an isolated synthetic room."""
import argparse
import asyncio
import os
import uuid

import httpx
from websockets.asyncio.client import connect


async def exercise(url, count):
    origin = {"Origin":url}
    password = os.environ["WIND_HOST_PASSWORD"]
    clients = [httpx.AsyncClient(base_url=url,headers=origin,trust_env=False) for _ in range(count)]
    async with httpx.AsyncClient(base_url=url,headers=origin,trust_env=False) as host:
        async def action(name, data):
            state=(await host.get("/api/state/host")).json()
            return (await host.post("/api/action/host",json=dict(action=name,data=data,
                    revision=state.get("revision"),id=uuid.uuid4().hex))).raise_for_status().json()
        created = False
        try:
            (await host.post("/api/login",json={"password":password})).raise_for_status()
            pin=(await action("create",{"scenario":"desert","team_count":4}))["state"]["pin"]
            created = True
            for i,client in enumerate(clients):
                (await client.post("/api/join",json={"pin":pin,"name":f"Synthetic {i+1}"})).raise_for_status()
            await action("assign",{})
            async def student_socket(client):
                cookie=client.cookies.get("wind_player")
                return await connect(url.replace("http","ws",1)+"/ws/student",origin=url,
                                     proxy=None,additional_headers={"Cookie":"wind_player="+cookie})
            sockets=await asyncio.gather(*(student_socket(c) for c in clients))
            try:
                await action("naming",{})
                import json
                async def naming(ws):
                    while True:
                        result=json.loads(await ws.recv())
                        if result["phase"]=="naming":
                            assert result["team"]["quorum"]==count//4
                            return result["revision"]
                revisions=await asyncio.wait_for(asyncio.gather(*(naming(s) for s in sockets)),10)
                assert len(set(revisions))==1
                await sockets[0].close()
                sockets[0]=await student_socket(clients[0])
                assert await asyncio.wait_for(naming(sockets[0]),5)==revisions[0]
                print(f"{count} concurrent student WebSockets, shared naming revision and reconnect: PASS")
            finally:
                await asyncio.gather(*(s.close() for s in sockets))
        finally:
            await asyncio.gather(*(c.aclose() for c in clients))
            if created:
                await action("delete_room",{})


async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--synthetic-room",action="store_true",required=True)
    args=parser.parse_args()
    for n in (4,12,24,36):
        await exercise(args.url.rstrip("/"),n)


if __name__=="__main__":
    asyncio.run(main())
