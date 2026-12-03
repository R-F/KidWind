from copy import deepcopy
from unittest import TestCase

from engine import Event, Scenario, canonical, factory, feasibility, score, world
from game import create, PRESETS


class EngineTests(TestCase):
    def setUp(self):
        content = factory()
        self.maps = {m["id"]:m for m in content["maps"]}
        self.events = {e["id"]:e for e in content["events"]}
        self.room = create({"scenario":"agriculture"},self.maps,self.events)
        self.team = dict(awards=[],studies={},hearings={})

    def test_accounting(self):
        self.assertFalse(score(self.room,self.team,{})["valid"])
        self.assertEqual(score(self.room,self.team,{})["cost"],0)
        site = lambda n: {"s01":{"count":n,"measures":[]}}
        self.assertEqual(score(self.room,self.team,site(1))["cost"],265000)
        three = score(self.room,self.team,site(3))
        self.assertEqual(three["cost"],645000)
        self.assertEqual(three["gross"],315)
        self.assertEqual(three["net"],306)
        self.assertEqual(three["reserve"],2355000)
        plan=site(3)|{"s02":{"count":1,"measures":[]}}
        self.assertEqual(score(self.room,self.team,plan)["cost"],880000)
        self.room["scenario"]["sites"][0]["distance"]="3.005"
        self.room["scenario"]["transmission"]=25001
        self.assertEqual(score(self.room,self.team,site(1))["sites"][0]["parts"]["route"],75128)

    def test_validation_and_wake(self):
        with self.assertRaises(ValueError):
            canonical({"s01":{"count":True,"measures":[]}},self.room["scenario"])
        forbidden=score(self.room,self.team,{"s03":{"count":1,"measures":[]}})
        self.assertFalse(forbidden["selectable"])
        self.assertFalse(score(self.room,self.team,{"s07":{"count":1,"measures":[]}})["valid"])
        results=[score(self.room,self.team,{"s01":{"count":n,"measures":[]}}) for n in range(1,10)]
        self.assertEqual(sorted(r["net"] for r in results),[r["net"] for r in results])
        self.assertTrue(all(0<=r["loss"]<=r["gross"]/2 for r in results))
        self.assertFalse(results[-1]["valid"])
        with self.assertRaises(ValueError):
            Event.model_validate(self.events["news-01"]|{"op":"execute"})
        with self.assertRaises(ValueError):
            Scenario.model_validate(self.room["scenario"]|{"sites":[self.room["scenario"]["sites"][0]]*2})

    def test_hearing_and_study(self):
        self.room["settings"]=PRESETS["Advanced"]
        self.team["hearings"]={"s01":{"concern":"Farm access"},"s02":{"concern":"Livestock"}}
        plan={"s01":{"count":2,"measures":["study"]}}
        result=score(self.room,self.team,plan)
        self.assertTrue(result["selectable"])
        self.assertFalse(result["valid"])
        self.team["hearings"]["s01"].update(decision="approve",fingerprint=result["sites"][0]["fingerprint"])
        self.assertTrue(score(self.room,self.team,plan)["valid"])
        self.team["studies"].update(result["new_studies"])
        self.assertEqual(score(self.room,self.team,plan)["reserve"],result["reserve"])
        self.assertEqual(score(self.room,self.team,plan)["new_studies"],{})
        self.assertFalse(score(self.room,self.team,{"s01":{"count":3,"measures":["study"]}})["valid"])
        modified=deepcopy(self.room["scenario"])
        modified["sites"][1]["approval"]-=1
        self.assertTrue(score(self.room,self.team,plan,modified)["valid"])
        modified["sites"][0]["approval"]-=1
        self.assertFalse(score(self.room,self.team,plan,modified)["valid"])

    def test_event_order_expiry_and_reversal(self):
        self.room["round"]=1
        self.room["events"]=[
            dict(event=self.events["news-13"],expires=None),
            dict(event=self.events["news-20"],expires=2),
        ]
        first=world(self.room)
        self.assertEqual(first,world(self.room))
        self.assertEqual(first["sites"][11]["energy"],169)
        self.assertEqual(first["sites"][11]["wake"],19)
        self.room["round"]=2
        self.assertEqual(world(self.room)["sites"][11]["wake"],14)
        self.room["events"][0]["reversed"]=True
        self.assertEqual(world(self.room)["sites"][11]["energy"],154)

    def test_every_map_and_preset_has_development(self):
        for map_id in self.maps:
            for preset in PRESETS:
                with self.subTest(map=map_id,preset=preset):
                    room=create({"scenario":map_id,"difficulty":preset},self.maps,self.events)
                    ramification=world(room)
                    self.assertTrue(feasibility(room,self.team,ramification))
