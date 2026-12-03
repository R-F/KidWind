"use strict";

// Positions are illustrative and use the same numbered site IDs as the factory scenarios.
function landscape(substation, positions) {
  const sites = Object.fromEntries(positions.map((point,index)=>[
    "s"+String(index+1).padStart(2,"0"), point
  ]));
  return {substation,sites};
}

const factoryLandscapes = {
  agriculture:landscape([218,331],[
    [198,43],[67,83],[355,106],[519,61],
    [490,146],[269,139],[360,199],[438,107],
    [128,160],[309,56],[98,291],[492,246],
    [326,248],[351,326],[202,246],[468,335]
  ]),
  mountain:landscape([541,330],[
    [239,34],[288,196],[412,46],[518,187],
    [377,133],[136,82],[211,235],[493,304],
    [150,170],[502,92],[65,127],[334,251],
    [96,324],[175,292],[443,239],[289,331]
  ]),
  coastal:landscape([503,222],[
    [145,53],[425,147],[262,38],[368,56],
    [178,127],[255,194],[466,190],[373,222],
    [104,233],[312,149],[325,279],[410,277],
    [424,106],[487,268],[190,316],[419,336]
  ]),
  desert:landscape([159,353],[
    [88,56],[49,163],[221,111],[348,39],
    [114,118],[60,225],[205,197],[309,222],
    [171,158],[105,295],[507,40],[303,105],
    [218,297],[470,283],[49,339],[342,318]
  ])
};

function landscapeFor(map) {
  return Object.hasOwn(factoryLandscapes,map.id)?factoryLandscapes[map.id]:null;
}
