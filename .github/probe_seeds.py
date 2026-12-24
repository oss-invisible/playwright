# Probe only: the seeds of the bench become the 71 that cover every discrete value of the profile (seeds 0..5999), and a job takes its quarter of them.
SEEDS = (0, 5, 16, 56, 65, 69, 79, 80, 109, 139, 152, 154, 156, 163, 170, 182, 195, 212, 231, 271, 297, 343, 388, 405, 410, 533, 537, 562, 571, 600, 660, 685, 699, 772, 775, 780, 809, 883, 926, 971, 1038, 1069, 1161, 1186, 1252, 1259, 1325, 1367, 1460, 1487, 1547, 1605, 1656, 1962, 1976, 2302, 2477, 2543, 2569, 2613, 2731, 3096, 3158, 3457, 3656, 4016, 4639, 4713, 4837, 4865, 5180)


def sub(path, old, new):
    text = open(path, encoding="utf-8", newline="").read()
    assert text.count(old) == 1, (path, old)
    open(path, "w", encoding="utf-8", newline="").write(text.replace(old, new))


sub("tests/_coherence.py", 'SEEDS = ((42, "it-IT"), (7, "en-AU"), (1234, "fr-FR"))',
    "SEEDS = tuple((s, ('it-IT', 'en-AU', 'fr-FR', 'en-US')[i % 4]) for i, s in enumerate(@))".replace("@", repr(SEEDS)))
block = 'SEEDS[int(os.environ.get("INVPW_SEEDS_BLOCK", "1")) - 1::4]'
sub("tests/test_every_road_reads_one_value_e2e.py", 'params=SEEDS, ids=["seed%d_%s" % pair for pair in SEEDS])',
    'params=' + block + ', ids=["seed%d_%s" % pair for pair in ' + block + '])')
