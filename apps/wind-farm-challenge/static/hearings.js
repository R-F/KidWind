"use strict";

const hearingTopics = {
  farm: {
    graphic:"🚜", caption:"Farm access",
    situation:"The farmer needs wide equipment to reach the fields during harvest. A turbine access road could share the route or create a bottleneck.",
    roles:"Farmer, farm equipment operator, company spokesperson",
    questions:["Where will farm vehicles pass during construction and after it ends?", "What access commitment would you put in writing, and who checks it?"]
  },
  water: {
    graphic:"🐟", caption:"Fishing and marine access",
    situation:"Local boat crews cross this area to reach fishing grounds. They want a route that stays safe in rough weather and during construction.",
    roles:"Fishing crew member, harbor representative, company spokesperson",
    questions:["Which routes would stay open while work is underway?", "How would you tell crews about closures and respond if a route proves unsafe?"]
  },
  habitat: {
    graphic:"🦆", caption:"Wildlife habitat",
    situation:"A wildlife monitor reports that animals use this area to travel or raise young. The community wants evidence that construction and maintenance will leave important habitat usable.",
    roles:"Wildlife monitor, nearby resident, company spokesperson",
    questions:["Which part of the site or season needs the most protection?", "What would you monitor, and what finding would trigger a change to the plan?"]
  },
  hills: {
    graphic:"⛰️", caption:"Slopes and public trails",
    situation:"Trail users worry that a new access road will cut across a trail. Neighbors downhill are concerned about sediment after heavy rain.",
    roles:"Trail user, downhill resident, company spokesperson",
    questions:["Where would the access road go, and how would you limit erosion?", "Who would inspect the road and trail after a storm?"]
  },
  coast: {
    graphic:"🏖️", caption:"Dunes and public access",
    situation:"Residents use the coast for walking and recreation. They want construction vehicles to stay clear of dunes and keep a safe public route open.",
    roles:"Coastal resident, parks steward, company spokesperson",
    questions:["Which route would the public use during construction?", "What would you do if vehicle tracks began damaging the dunes?"]
  },
  roads: {
    graphic:"🚧", caption:"Road access and dust",
    situation:"Neighbors share roads with construction crews. They expect deliveries to keep service access open and want a plan for dust and disruption.",
    roles:"Neighbor, road maintenance worker, company spokesperson",
    questions:["When and where would construction traffic travel?", "How would neighbors report a problem and know that it was addressed?"]
  }
};

const terrainTopics = {
  pasture:"farm", cropland:"farm", orchard:"farm", marine:"water",
  wetland:"habitat", forest:"habitat", scrub:"habitat", ridge:"hills", coastal:"coast"
};

function hearingTopic(terrain) {
  return hearingTopics[terrainTopics[terrain]] || hearingTopics.roads;
}
