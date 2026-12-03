"""Reproduce the checked-in factory content. Rows are authored, not randomized."""
import json
from pathlib import Path

MAPS = [
    ("agriculture", "Agricultural Valley", "Share productive farmland and preserve farm access.", [
        ("North Pasture","pasture",5,25,3,105,82), ("Hay Meadow","pasture",4,20,2,85,87),
        ("School Buffer","protected",0,0,1,90,0), ("Orchard Edge","orchard",2,45,2,94,72),
        ("East Fields","cropland",5,30,4,115,76), ("Farm Lane","cropland",3,20,1,78,75),
        ("Canal Crossing","wetland",2,72,2,100,62), ("Grain Depot","industrial",3,30,1,72,90),
        ("West Fields","cropland",6,24,5,120,83), ("Calving Paddock","pasture",2,26,3,88,66),
        ("Marsh Preserve","protected",0,0,3,116,0), ("Bluff Farm","ridge",4,52,5,154,68),
        ("Co-op Lot","industrial",2,25,1,66,91), ("South Bench","ridge",3,59,6,165,72),
        ("Pump Station","cropland",3,22,2,80,82), ("Old Mill Hill","ridge",4,43,4,142,73)]),
    ("mountain", "Mountain Region", "Balance ridge winds against steep roads and trail impacts.", [
        ("Raven Summit","ridge",4,99,8,224,71), ("Switchback","ridge",3,72,5,177,70),
        ("Alpine Refuge","protected",0,0,7,230,0), ("Quarry","industrial",4,35,2,92,88),
        ("Pine Saddle","forest",5,65,6,157,78), ("Granite Face","ridge",2,120,9,245,65),
        ("Trail Junction","forest",2,62,4,124,60), ("Valley Yard","industrial",5,22,1,66,90),
        ("Cedar Shoulder","forest",4,64,4,143,77), ("Avalanche Run","protected",0,0,6,180,0),
        ("Fire Lookout","ridge",3,90,7,201,72), ("South Pass","ridge",6,76,6,186,79),
        ("Reservoir Verge","wetland",3,65,3,134,73), ("Pine Camp","forest",2,55,3,111,68),
        ("East Foothill","pasture",4,38,3,110,83), ("Timber Road","forest",4,45,2,106,76)]),
    ("coastal", "Coastal Region", "Compare steadier offshore winds with fishing access and costly connections.", [
        ("North Shoal","marine",5,112,9,245,70), ("Harbor Works","industrial",5,31,2,104,89),
        ("Seal Sanctuary","protected",0,0,8,246,0), ("Salt Meadow","wetland",3,64,4,135,68),
        ("East Bank","marine",6,108,12,260,77), ("Fishing Reach","marine",4,93,7,205,61),
        ("Port Storage","industrial",3,28,1,89,91), ("Dune Edge","coastal",3,42,3,123,75),
        ("Outer Shelf","marine",4,130,15,280,78), ("Breakwater","coastal",3,62,3,150,83),
        ("Tern Colony","protected",0,0,5,175,0), ("South Point","coastal",4,55,4,159,74),
        ("Bay Flats","wetland",3,72,6,158,71), ("Pilot Station","coastal",2,40,2,114,81),
        ("West Sound","marine",5,97,8,220,73), ("Cliff Walk","ridge",3,70,5,175,67)]),
    ("desert", "Desert Basin", "Weigh long transmission routes against open terrain and wildlife corridors.", [
        ("Dry Lake","basin",7,25,6,127,86), ("Solar Yard","industrial",4,24,1,79,91),
        ("Tortoise Reserve","protected",0,0,6,137,0), ("Mesa Rim","ridge",4,62,11,197,75),
        ("Salt Pan","basin",6,32,8,144,81), ("Rail Spur","industrial",4,26,2,87,88),
        ("Flash Flood Wash","protected",0,0,4,99,0), ("Yucca Flats","scrub",5,43,6,131,74),
        ("Basin Gate","basin",4,31,4,111,85), ("Dune Crest","scrub",3,57,9,165,72),
        ("Far Mesa","ridge",5,66,16,225,82), ("Ranger Track","scrub",3,45,5,113,71),
        ("Gravel Bench","basin",4,30,4,116,87), ("Lost Canyon","ridge",3,75,13,205,68),
        ("Water Depot","industrial",3,25,2,77,89), ("Lizard Corridor","scrub",4,52,7,147,69)])
]

CONCERNS = {
    "pasture": "Keep livestock routes open", "cropland": "Preserve tractor access",
    "orchard": "Protect harvest lanes", "industrial": "Keep service roads clear",
    "ridge": "Reduce road erosion and preserve viewpoints", "forest": "Preserve trail and habitat connections",
    "wetland": "Protect nesting habitat", "marine": "Keep fishing and habitat corridors open",
    "coastal": "Protect dunes and pedestrian access", "basin": "Control road dust",
    "scrub": "Maintain wildlife crossings", "protected": "Protected land or unsafe terrain"
}

EVENTS = [
    ("Steel shortage","Suppliers report a shortage of turbine steel.","purchase","mul",115,None,0),
    ("Factory expansion","A new factory increases turbine supply.","purchase","mul",90,None,0),
    ("Copper delay","Cable suppliers announce a temporary surcharge.","transmission","add",5000,None,2),
    ("Grid upgrade","The utility reduces connection fees.","connection","add",-4000,None,0),
    ("Grid congestion","New grid capacity is more costly this round.","connection","add",8000,None,1),
    ("Road washout","Crews face higher access costs on ridges.","install","add",22000,"ridge",2),
    ("Trail partnership","Shared access improvements reduce forest installation costs.","install","mul",85,"forest",0),
    ("Barge shortage","A vessel shortage increases offshore installation prices.","install","add",30000,"marine",2),
    ("Port expansion","Extra berth space lowers offshore installation costs.","install","mul",85,"marine",0),
    ("Dust rules","Construction road controls add installation costs in basins.","install","add",12000,"basin",0),
    ("Farm access grant","A regional fund rewards companies for participating.","funding","add",150000,None,0),
    ("Classroom energy grant","Every company receives an equal project grant.","funding","add",100000,None,0),
    ("Ridge measurements","New measurements raise fictional ridge energy estimates.","energy","mul",110,"ridge",0),
    ("Calmer coastal winds","Revised measurements lower coastal estimates.","energy","mul",90,"coastal",0),
    ("Offshore measurements","Buoys report more consistent fictional offshore winds.","energy","mul",108,"marine",0),
    ("Basin wind season","Strong seasonal winds raise modeled basin output.","energy","mul",115,"basin",2),
    ("Field measurements","New instruments improve field energy estimates.","energy","add",8,"cropland",0),
    ("Forest turbulence","Revised estimates increase forest wake penalties.","wake","add",4,"forest",0),
    ("Wake controller","A turbine controller reduces density penalties.","wake","mul",75,None,0),
    ("Ridge turbulence","A wind survey increases modeled ridge wake losses.","wake","add",5,"ridge",0),
    ("Farm petition","Farmers ask for stronger access commitments.","approval","add",-10,"cropland",0),
    ("Fishing petition","Fishing groups request more space around turbines.","approval","add",-9,"marine",0),
    ("Trail agreement","Trail associations support improved access.","approval","add",9,"forest",0),
    ("Wetland buffer","A seasonal nesting buffer reduces available capacity.","capacity","add",-1,"wetland",2),
    ("Wildlife crossing","A new corridor reduces scrubland capacity.","capacity","add",-1,"scrub",0),
    ("Storm preparation","Temporary storm precautions increase coastal installation costs.","install","add",16000,"coastal",1),
    ("Route rebate","A transmission rebate reduces the per-kilometer price.","transmission","mul",80,None,0),
    ("Permitting review","Community thresholds rise near wetland habitats.","threshold","add",8,"wetland",0),
    ("Factory inspection","Inspection temporarily increases the price of turbines.","purchase","add",17000,None,1),
    ("Quarry equipment","Industrial sites benefit from construction equipment already on-site.","install","mul",70,"industrial",0),
]

if __name__ == "__main__":
    maps = []
    for key, name, description, rows in MAPS:
        sites = []
        for index, (label, terrain, capacity, install, km, energy, approval) in enumerate(rows):
            sites.append(dict(
                id=f"s{index+1:02}", name=label, terrain=terrain,
                tags=[tag for tag, terrains in {"wildlife": {"wetland","scrub","marine","forest"},
                      "working-land": {"pasture","cropland","orchard"}, "steep": {"ridge"}}.items()
                      if terrain in terrains],
                x=65+(index%4)*135+(index//4%2)*23, y=47+(index//4)*82+(index%3)*9,
                capacity=capacity, restriction=CONCERNS[terrain] if not capacity else "",
                install=install*1000, distance=str(km), energy=energy,
                wake={"ridge": 14, "marine": 11, "basin": 17}.get(terrain, 9),
                approval=approval, sensitivity=4 if terrain=="industrial" else 6,
                threshold=55, concern=CONCERNS[terrain],
                required=["buffer"] if terrain in {"marine","wetland"} else [],
                measures=[] if not capacity else [
                    dict(id="buffer", name=CONCERNS[terrain], cost=28000, approval=13, study=False),
                    dict(id="study", name="Survey impacts and adapt the construction plan", cost=18000,
                         approval=9, study=True)],
            ))
        maps.append(dict(id=key, version=1, name=name, description=description, sites=sites,
                         substation=[285, 324], purchase=150000, transmission=25000,
                         connection=15000, budget=3000000))
    events = [dict(id=f"news-{index:02}", title=title, narrative=narrative, field=field,
                   op=op, value=value, terrain=terrain, duration=duration)
              for index,(title,narrative,field,op,value,terrain,duration) in enumerate(EVENTS,1)]
    Path(__file__).with_name("factory.json").write_text(json.dumps(dict(maps=maps,events=events), indent=2)+"\n")
