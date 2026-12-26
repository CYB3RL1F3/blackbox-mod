# test_busfast.py part 5: the CYBERBOX 2.4 image (base of 2.5) on host/busmix.py: per master setting, the digest of its 12
# blocks' output digests and its mean instructions a block (blocks 2-11)
# 2.6 (owner-approved 26 Dec): prism, prism_d4, comp6, smash and prism_d2 begin with an owner-approved switch step
# (2.6 F5 Limit entry/exit, F6 Prism Vibrato/Cassette fill, F7 Prism Space). The same tree with 2.5's prism.c / comp.c /
# compm.c / smash.c gives their 2.4 digests, and test_fxedit.py pins the switch behaviour. Costs stay 2.4's.
BUS_DIGESTS = {
    "base": ("a4641d5039e6f080", 348251),
    "vhs": ("fd94c37f1c96b61b", 373820),
    "prism": ("2e9d153bb752874e", 412177),
    "prism_d4": ("4c04b2aaee02ff66", 392566),
    "tape": ("1aa8f5e2ebc17a55", 530263),
    "comp1": ("c5b73139db1057a2", 350285),
    "comp2": ("99b7018bb7505ffe", 355545),
    "comp4": ("ac04101ad9918901", 338307),
    "comp6": ("9f0024abefac5915", 344843),
    "smash": ("e26f9b156634111e", 392840),
    "comp0": ("07dd41357dcf8c13", 326696),
    "clipC": ("342dabf207523fe1", 383120),
    "clipD": ("f1e924c3f36f7cbb", 380250),
    "munchi": ("3d7164cb603e267c", 316098),
    "motion": ("40bfb0fcc2ce307a", 343003),
    "relapse": ("7f9a3a475005f786", 347862),
    "confetti": ("f3fe0f2d008c988c", 335334),
    "rta": ("3be001e8c88e92d3", 331395),
    "comp3": ("46531abee80a3e9b", 352205),
    "comp5": ("fc647ccdd627601b", 349239),
    "comp7": ("0ec0c02298faad4e", 412178),
    "vhs0": ("4441d33445147b7a", 388927),
    "tape0": ("956a560f3920b933", 513546),
    "prism0": ("d525fbd38bba61b2", 420120),
    "clipC0": ("fb3a6e24007c3644", 359463),
    "clipD0": ("a84278f8ed50530d", 375069),
    "tape_hi": ("ced172872dbed0f6", 521070),
    "vhs_hi": ("172aa7bbb77fcfff", 181428),
    "prism_d2": ("ffb5eb5ce5e18b3e", 419808),
    "smash_clipD_tape": ("29ae62a59c164b03", 596595),
}
