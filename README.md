# Corgi Astronaut Slurping Ramen in Zero Gravity

A make.fun bounty entry: one original picture of a cheerful corgi in a tiny
astronaut suit, floating beside a round window over Earth, slurping instant
ramen with chopsticks while the noodles, broth droplets, a boiled egg, a
narutomaki fish cake and one escaping shrimp drift around in zero gravity.

## How it works

`main.py` is pure Python standard library — no image library, no downloaded
or copied art, no external assets. The whole scene is drawn by the program's
own rasteriser:

- scanline-filled ellipses (including rotated ones), polygons and thick
  round-capped strokes, with circular clipping for the window and Earth;
- wavy noodle strands, a loop-de-loop slurp strand, and a heart-shaped
  runaway noodle generated from parametric curves;
- the scene is rendered at twice the final resolution and box-downsampled,
  which gives clean anti-aliased edges;
- the PNG is encoded by hand with `zlib` and `struct`.

## Run

```sh
python3 main.py
```

Writes `entry.png` (1024×1024, well under 1 MiB) to `$MAKEFUN_OUTPUT_DIR`,
defaulting to `/output`.

## License

MIT — see `LICENSE`.
