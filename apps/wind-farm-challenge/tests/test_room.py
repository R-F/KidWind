from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from main import Store, make_app

ORIGIN={"origin":"http://testserver"}
PASSWORD="fixture password"


class RoomTests(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"room.sqlite3"
        self.app=make_app(self.path,PASSWORD)
        self.host=TestClient(self.app)
        self.display=TestClient(self.app)
        self.players=[TestClient(self.app) for _ in range(4)]
        self.assertEqual(self.host.post("/api/login",headers=ORIGIN,json={"password":PASSWORD}).status_code,200)
        self.sequence=0
        self.act("create",{"scenario":"agriculture","team_count":2,"seconds":1})

    def get(self, client=None, role="host"):
        return (client or self.host).get("/api/state/"+role).json()

    def send(self, action, data, client, role, revision=None, uid=None):
        self.sequence+=1
        return client.post("/api/action/"+role,headers=ORIGIN,json=dict(action=action,data=data,
            revision=self.get(client,role).get("revision") if revision is None else revision,
            id=uid or f"fixture-{self.sequence:08}"))

    def act(self, action, data=None, client=None, role="host"):
        response=self.send(action,data or {},client or self.host,role)
        self.assertEqual(response.status_code,200,response.text)
        return response.json()

    def setup_round(self):
        pin=self.get()["pin"]
        for index,client in enumerate(self.players):
            response=client.post("/api/join",headers=ORIGIN,json={"name":f"Fixture {index}","pin":pin})
            self.assertEqual(response.status_code,200,response.text)
        self.act("assign")
        self.assertEqual([t["quorum"] for t in self.get()["teams"]],[2,2])
        self.act("naming")
        for client in self.players:
            self.act("name",{"name":"Wind Company"},client,"student")
        for client in self.players:
            ballot=self.get(client,"student")["team"]["names"]
            self.act("name_vote",{"choice":ballot[0]["id"]},client,"student")
        for key in ["1","2"]:
            self.act("resolve_name",{"team":key})
        self.assertEqual(len({t["name"] for t in self.get()["teams"]}),2)
        self.act("tutorial")
        self.assertEqual(self.send("open",{},self.players[0],"student").status_code,400)
        self.act("open")
        return {key:[c for c in self.players if self.get(c,"student")["team"]["id"]==key] for key in ["1","2"]}

    def publish(self,clients,count=2,site="s01"):
        client=clients[0]
        plan={site:{"count":count,"measures":[]}}
        self.act("publish",{"plan":plan},client,"student")
        proposal=next(p for p in self.get(client,"student")["team"]["proposals"] if p["own"])
        for client in clients:
            self.act("vote",{"choice":proposal["id"]},client,"student")
        return proposal["id"]

    def test_site_hearing_applies_globally_only_to_designs_using_it(self):
        teams = self.setup_round()
        first = self.publish(teams["1"], 3)
        second = self.publish(teams["2"], 2, site="s02")
        self.act("hearing", {"site": "s01"})
        one, two = self.get()["teams"]
        self.assertTrue(one["proposals"][0]["score"]["pending"])
        self.assertTrue(two["proposals"][0]["score"]["valid"])
        self.assertEqual(two["proposals"][0]["id"], second)
        late = self.publish(teams["2"], 3)
        self.act("hearing_decision", {"team": "1", "site": "s01", "choice": first, "decision": "approve"})
        one, two = self.get()["teams"]
        self.assertTrue(one["ready"])
        self.assertFalse(two["ready"])
        self.assertTrue(two["proposals"][0]["score"]["pending"])
        self.act("hearing_decision", {"team": "2", "site": "s01", "choice": late, "decision": "approve"})
        self.assertTrue(all(team["ready"] for team in self.get()["teams"]))

    def test_end_to_end_hearing_funding_and_archive(self):
        teams=self.setup_round()
        self.publish(teams["1"],3)
        self.publish(teams["2"],1)
        self.act("pause")
        self.assertIsNone(self.get()["deadline"])
        self.act("extend",{"seconds":60})
        self.act("resume")
        self.act("close")
        self.act("checkpoint")
        event={"event":"news-01"}
        self.assertTrue(self.act("preview",event)["changes"])
        revision=self.get()["revision"]
        for _ in range(2):
            self.assertEqual(self.send("event",event,self.host,"host",revision,"repeat-fixture-0001").status_code,200)
        self.assertEqual(len(self.get()["events"]),1)
        self.act("hearing",{"site":"s01"})
        self.assertFalse(self.get()["teams"][0]["official"]["score"]["valid"])
        self.act("fund",{"teams":["1"],"amount":100000,"reason":"Fixture investor award"})
        self.act("open")
        self.assertEqual(self.get()["round"],2)
        choice=self.publish(teams["1"],4)
        self.publish(teams["2"],1)
        self.assertFalse(self.get()["teams"][0]["ready"])
        self.act("hearing_decision",{"team":"1","site":"s01","choice":"official","decision":"approve"})
        candidate=self.get()["teams"][0]["proposals"][0]
        self.assertIn("different design",candidate["score"]["pending"][0])
        self.assertEqual(candidate["votes"],2)
        self.assertFalse(self.get()["teams"][0]["ready"])
        self.act("close")
        self.assertTrue(self.get()["teams"][0]["official"]["score"]["pending"])
        self.act("hearing_decision",{"team":"1","site":"s01","choice":choice,"decision":"approve"})
        approved=self.get()["teams"][0]
        self.assertEqual(approved["official"]["score"]["pending"],[])
        self.assertEqual(approved["proposals"][0]["votes"],2)
        self.assertTrue(approved["ready"])
        self.act("checkpoint")
        self.act("display",{"view":"standings","standings":True})
        self.assertIn("standings",self.get(self.display,"display"))
        self.act("end")
        self.assertEqual(self.get()["winners"],["1"])
        self.assertEqual(self.display.get("/api/hall").status_code,401)
        self.act("finalize")
        self.assertEqual(self.get()["phase"],"complete")
        db=Store(self.path)
        with db.connection() as conn:
            room=db.load(conn)
            self.assertEqual(room["players"],{})
            self.assertEqual(room["teams"],{})
            self.assertEqual(len(room["results"]),1)
        restarted=TestClient(make_app(self.path,PASSWORD))
        restarted.post("/api/login",headers=ORIGIN,json={"password":PASSWORD})
        hall=restarted.get("/api/hall?funding=100000").json()
        self.assertEqual(len(hall),1)
        self.assertEqual(hall[0]["score"]["count"],4)
        self.assertEqual(len(hall[0]["participants"]),2)
        self.assertEqual(restarted.get("/api/hall?map_id=desert").json(),[])
        self.assertIn("Participants",restarted.get("/api/hall?format=csv").text)
        self.assertEqual(restarted.delete("/api/hall/"+hall[0]["id"],headers=ORIGIN).status_code,200)

    def test_isolation_recovery_stale_and_concurrency(self):
        teams=self.setup_round()
        one,two=teams["1"]
        other=teams["2"][0]
        other_choice=self.publish(teams["2"])
        self.assertEqual(self.send("vote",{"choice":other_choice},one,"student").status_code,400)
        self.assertNotIn(other_choice,str(self.get(one,"student")))
        self.assertNotIn("Fixture",str(self.get(self.display,"display")))
        self.assertEqual(other.get("/api/state/host").status_code,401)
        self.assertEqual(other.post("/api/join",json={"pin":self.get()["pin"]}).status_code,403)
        revision=self.get()["revision"]
        data={"plan":{"s01":{"count":1,"measures":[]}}}
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies=list(pool.map(lambda c:self.send("publish",data,c,"student",revision),(one,two)))
        self.assertEqual(sorted(r.status_code for r in replies),[200,409])
        pin=self.get()["pin"]
        with one.websocket_connect("/ws/student",headers=ORIGIN) as socket:
            self.assertEqual(socket.receive_json()["team"]["id"],"1")
            self.act("pause")
            self.assertIsNone(socket.receive_json()["deadline"])
        name=self.get(one,"student")["identity"]
        person=next(p for p in self.get()["players"] if p["name"]==name)
        recovery=self.act("recover",{"player":person["id"]})["recovery"]
        self.assertEqual(self.get(one,"student")["phase"],"join")
        self.assertEqual(one.post("/api/join",headers=ORIGIN,json={"pin":pin,"name":name}).status_code,400)
        restarted=TestClient(make_app(self.path,PASSWORD))
        self.assertEqual(restarted.post("/api/join",headers=ORIGIN,json={"recovery":recovery}).json()["identity"],name)
        self.assertEqual(len(self.get()["players"]),4)

    def test_no_winner_then_cowinners(self):
        teams=self.setup_round()
        self.act("close")
        for key in teams:
            self.act("resolve",{"team":key,"provisional":True})
        self.act("checkpoint")
        self.act("end")
        self.assertEqual(self.get()["winners"],[])
        self.assertEqual(self.send("finalize",{},self.host,"host").status_code,400)
        self.act("reopen")
        for clients in teams.values():
            self.publish(clients)
        self.act("close")
        self.act("checkpoint")
        self.act("end")
        self.assertEqual(self.get()["winners"],["1","2"])
        self.act("finalize")
        self.assertEqual(len(self.host.get("/api/hall").json()),2)
        self.act("create", {"scenario": "desert"})
        active_room = self.host.get("/api/state/host").json()
        self.assertEqual(self.display.delete("/api/hall",headers=ORIGIN).status_code,401)
        self.assertEqual(self.players[0].delete("/api/hall",headers=ORIGIN).status_code,401)
        self.assertEqual(self.host.delete("/api/hall").status_code,403)
        self.assertEqual(self.host.delete("/api/hall?map_id=desert",headers=ORIGIN).json(),{"deleted":2})
        self.assertEqual(self.host.get("/api/hall").json(),[])
        self.assertEqual(self.host.delete("/api/hall",headers=ORIGIN).json(),{"deleted":0})
        self.assertEqual(self.host.get("/api/state/host").json()["revision"],active_room["revision"])
        self.assertEqual(self.host.get("/api/state/host").json()["pin"],active_room["pin"])

    def test_revision_clears_votes_and_runoff_uses_reserve(self):
        teams=self.setup_round()
        one,two=teams["1"]
        self.publish(teams["1"],2)
        self.act("publish",{"plan":{"s01":{"count":3,"measures":[]}}},one,"student")
        self.assertIsNone(self.get(two,"student")["team"]["own_vote"])
        self.act("publish",{"plan":{"s02":{"count":1,"measures":[]}}},two,"student")
        choices=self.get(one,"student")["team"]["proposals"]
        for client,p in zip([one,two],choices):
            self.act("vote",{"choice":p["id"]},client,"student")
        self.act("close")
        self.assertEqual(len(self.get()["teams"][0]["runoff"]),2)
        for client,p in zip([one,two],choices):
            self.act("vote",{"choice":p["id"]},client,"student")
        self.act("resolve",{"team":"1"})
        self.assertEqual(self.get()["teams"][0]["official"]["score"]["count"],3)

    def test_advisory_timeout_and_restart_with_active_timer(self):
        from unittest.mock import patch
        teams=self.setup_round()
        with patch("game.time.time",return_value=self.get()["deadline"]+20):
            self.assertEqual(self.get()["phase"],"round")
            self.act("pause")
        self.assertEqual(self.get()["remaining"],0)
        self.act("extend",{"seconds":60})
        self.act("resume")
        before=self.get()
        restarted=TestClient(make_app(self.path,PASSWORD))
        restarted.post("/api/login",headers=ORIGIN,json={"password":PASSWORD})
        after=restarted.get("/api/state/host").json()
        self.assertEqual(after["deadline"],before["deadline"])
        self.assertEqual(after["round"],1)
        self.assertEqual(len(teams["1"]),2)

    def test_custom_version_snapshot_and_factory_immutability(self):
        catalog=self.host.get("/api/catalog").json()
        original=catalog["maps"][0]
        self.assertEqual(self.send("save_scenario",original,self.host,"host").status_code,400)
        new=original|{"id":"fixture-variant","overrides":{"event_limit":3}}
        self.assertEqual(self.act("save_scenario",new)["version"],1)
        self.act("delete_room")
        self.act("create",{"scenario":"fixture-variant"})
        self.assertEqual(self.get()["settings"]["event_limit"],3)
        self.assertEqual(self.act("save_scenario",new|{"purchase":200000})["version"],2)
        self.assertEqual(self.get()["scenario"]["version"],1)
        self.assertEqual(self.get()["scenario"]["purchase"],150000)
