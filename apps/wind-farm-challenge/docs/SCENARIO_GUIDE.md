# Scenario editor

Under **Scenario and event editors**, select a factory source. Change the ID to a unique lowercase custom ID, edit the JSON and choose **Validate and save**. Resaving a custom map ID increments its version. The app copies map and event definitions into a room at creation.

A map defines its label, version, description, substation coordinates, cost parameters, default budget, optional mechanic overrides and 1–32 sites. Each site has a unique ID, terrain and optional targeting tags, coordinates, capacity, restriction reason, installation cost, distance string, energy, wake and approval values, concern, measures and required measure IDs. A factory protected area has zero capacity and a reason. Measure IDs are unique within their site. Valid coordinates fit the SVG canvas. Use `content/factory.json` as examples.

An event consists of a title, bulletin, target field, operator, integer value, optional terrain tag and duration. Zero duration is cumulative. Fields are `purchase`, `transmission`, `connection`, `funding`, `capacity`, `install`, `energy`, `wake`, `approval` and `threshold`. Operators are `set`, `add` and `mul`. A multiplication value of 115 means 115%. A funding event is a positive, permanent grant to each company. Targets match the site terrain or an explicit targeting tag. Custom event effects never enable a protected location.

Before using a variant with students, open a practice room, preview events and try plans under its intended budget and preset. A preview warns if it cannot find a valid single-site configuration for each company; intentional override is available.
