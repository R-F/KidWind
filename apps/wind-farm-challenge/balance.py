"""Developer-only balance checks. Never imported by the classroom server."""
from itertools import combinations

from engine import factory, feasibility, score, world
from game import PRESETS, create

EMPTY_TEAM = dict(awards=[],studies={},hearings={})


def options(room, scenario, site):
    good = {0:(0,0)}
    ids = [item["id"] for item in site["measures"]]
    for count in range(1,site["capacity"]+1):
        for size in range(len(ids)+1):
            for measures in combinations(ids,size):
                result = score(room,EMPTY_TEAM,{site["id"]:dict(count=count,measures=list(measures))},scenario)
                if result["valid"]:
                    candidate = room["budget"]-result["reserve"], result["net"]
                    if count not in good or candidate[0]<good[count][0]:
                        good[count]=candidate
    return good


def optimize(room, strategy="all"):
    scenario = world(room)
    sites = scenario["sites"]
    if strategy=="high-wind":
        sites=sorted(sites,key=lambda s:s["energy"],reverse=True)[:8]
    if strategy=="low-cost":
        sites=sorted(sites,key=lambda s:s["install"]+float(s["distance"])*scenario["transmission"])[:8]
    if strategy=="community":
        sites=[s for s in sites if s["approval"]>=76]
    cap=room["budget"]*(80 if strategy=="reserve" else 100)//100
    max_sites=3 if strategy=="concentrated" else len(sites)
    frontier={0:{0:0}}
    for site in sites:
        next_frontier={}
        for used,states in frontier.items():
            for count,(added,captured) in options(room,scenario,site).items():
                if (strategy=="distributed" and count>2) or used+bool(count)>max_sites:
                    continue
                target=next_frontier.setdefault(used+bool(count),{})
                for cost,net in states.items():
                    if cost+added<=cap and net+captured>target.get(cost+added,-1):
                        target[cost+added]=net+captured
        frontier={}
        for used,states in next_frontier.items():
            best=-1
            frontier[used]={}
            for cost,net in sorted(states.items()):
                if net>best:
                    frontier[used][cost]=best=net
    return max(net for states in frontier.values() for net in states.values())


def main():
    content=factory()
    maps={m["id"]:m for m in content["maps"]}
    events={e["id"]:e for e in content["events"]}
    strategies=("all","concentrated","distributed","high-wind","low-cost","community","reserve")
    print("| Map | Preset | "+" | ".join(strategies)+" | No single-event witness | No sequence witness |")
    print("|"+" --- |"*11)
    for name in maps:
        for preset in PRESETS:
            room=create({"scenario":name,"difficulty":preset},maps,events)
            room["round"]=1
            results=[optimize(room,strategy) for strategy in strategies]
            single=sequence=0
            def possible(keys):
                awards=[dict(amount=events[key]["value"]) for key in keys if events[key]["field"]=="funding"]
                room["events"]=[dict(event=events[key],expires=None) for key in keys]
                return feasibility(room,EMPTY_TEAM|{"awards":awards},world(room))
            for key in events:
                single+=not possible([key])
            for keys in (["news-01","news-03","news-05"],["news-22","news-25","news-28"],
                         ["news-11","news-27","news-19"],["news-08","news-16","news-26"]):
                sequence+=not possible(keys)
            print("| "+" | ".join(map(str,[name,preset,*results,single,sequence]))+" |",flush=True)


if __name__=="__main__":
    main()
