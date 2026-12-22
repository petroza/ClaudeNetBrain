# Rules - weather_studio

- Blender 3.5, EEVEE, meters (1 unit = 1 m), Z up, the camera looks along +Y.
- A part lives in a collection named exactly after its task ID; its objects are named `<ID>_something`.
- Build inside the box of the same name in `blockout.blend` (tolerance 0.05 m). Do not move the part.
- Materials only from the palette in `rules.json` (taken by name, never created anew).
- At most 5000 triangles per part after modifiers.
- Textures must be packed into the part file.
