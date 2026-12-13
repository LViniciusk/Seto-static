#!/usr/bin/env python3
"""Build the Pure GX Free Duel roster, cut-ins and Japanese voice banks."""
import argparse
from dataclasses import dataclass
import json
import os
import re
import struct

import build_gx_carddb as gx


@dataclass(frozen=True)
class Character:
    guest_id: int
    guest_recipe: int
    name: str
    stem: str
    face: str
    tf3_recipe: int
    voice_main: int
    voice_start: int
    scene_suffix: int
    joints: tuple[int, ...]
    effects: tuple[tuple[int, ...], ...]
    archive: str = ""
    portrait_variant: int = 0
    student_face: int | None = None

    @property
    def dialogue_archive(self):
        if self.student_face is None:
            return self.cutin
        # TF3 0x03060c1c uses GetStudentVoiceIdx (EBOOT 0x32c78).
        return f"zakov{50 + (self.voice_main - 478) // 7:02}"

    @property
    def cutin(self):
        return self.archive or f"cutin_{self.stem}01"


# TF3 duel-draw costume 0 joint selectors and socket transforms.
# Socket order is 42–46, corresponding to 37–41 in TF1.
CHARACTERS = (
    Character(137, 336, "Yubel", "yuberu", "YUBEL", 205, 387, 390, 204,
              (42, 0, 0, 0, 19, 22, 23, 24, 25, 53, 54, 26, 27, 60, 4, 2, 1,
               9, 7, 6, 35, 34, 33, 41, 40, 39, 12, 0, 0, 34, 0, 28, 29),
              ((0xc117d429, 0xc03184a7, 0x3b370d5b, 0xbbe50f23, 0x3f3502ae, 0x3be50f1f, 0x3f3502b1),
               (0x40fe54ce, 0x40dfb2c6, 0xc0335de2, 0x3814c188, 0xbac6f676, 0xbc6e8445, 0x3f7ff8fb),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0x41c9ab0b, 0xbfd30b4b, 0xc18a4de4, 0xbca94025, 0xbf7bde49, 0x3dbfca7b, 0xbe1ab1a9),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(138, 337, "Mister T", "mistert", "MISTERT", 209, 394, 397, 205,
              (9, 0, 0, 0, 36, 40, 28, 29, 30, 31, 32, 33, 34, 39, 15, 13, 12,
               20, 18, 17, 3, 2, 1, 8, 7, 6, 23, 0, 0, 2, 0, 0, 0),
              ((0xc1069e7c, 0xc00eee68, 0xbf0fd55e, 0xbd5f7f28, 0x3f3479c8, 0x3d5f7cb0, 0x3f347bc7),
               (0x41aeb86b, 0x3ef07710, 0xc15c6222, 0xb1d457db, 0xbe13c38c, 0xb45d910e, 0x3f7d5218),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0x407a160f, 0x3ef18354, 0xc160d4b3, 0x32a71301, 0x3dbbbb84, 0xb462d136, 0x3f7eec14),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(139, 338, "Fujiwara", "fujiwara", "FUJIWARA", 213, 380, 383, 206,
              (10, 60, 62, 63, 49, 48, 32, 33, 34, 35, 36, 37, 38, 68, 16, 14, 13,
               21, 19, 18, 3, 2, 1, 9, 8, 7, 24, 0, 0, 61, 64, 52, 53),
              ((0xc109f487, 0xc0100c21, 0xbf0f99be, 0xbd6d3c6c, 0x3f34693c, 0x3d51be71, 0x3f348b47),
               (0xc1caee64, 0x406881d0, 0xc14129d6, 0x320fcba6, 0xb0946f1f, 0x3b154bbc, 0x3f7fffd4),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xc2310cef, 0x400e729d, 0xc133b617, 0xbbd5125b, 0x3d79bc7f, 0xbac7c906, 0x3f7f849c),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(140, 339, "Tyranno Hassleberry", "kenzan", "KENZAN", 63, 79, 82, 105,
              (63, 65, 64, 67, 30, 51, 52, 53, 54, 55, 56, 57, 58, 0, 15, 5, 2,
               16, 6, 3, 47, 35, 18, 49, 37, 19, 7, 0, 0, 66, 69, 26, 27),
              ((0xc1069e7c, 0xc00eee68, 0xbf0fd55e, 0xbd5f7f28, 0x3f3479c8, 0x3d5f7cb0, 0x3f347bc7),
               (0xc1caee64, 0x406881d0, 0xc14129d6, 0x320fcba6, 0xb0946f1f, 0x3b154bbc, 0x3f7fffd4),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xc2310cef, 0x400e729d, 0xc133b617, 0xbbd5125b, 0x3d79bc7f, 0xbac7c906, 0x3f7f849c),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(141, 340, "Aster Phoenix", "ed", "EDO", 67, 58, 61, 106,
              (54, 53, 57, 58, 30, 44, 45, 46, 47, 48, 49, 50, 51, 0, 15, 7, 2,
               16, 8, 3, 40, 34, 18, 42, 35, 20, 9, 0, 0, 56, 61, 24, 25),
              ((0xc100d93b, 0xc00f8bea, 0xbf41e2a3, 0xbd5f7e04, 0x3f347ac6, 0x3d5f7e25, 0x3f347ac8),
               (0xc1caec79, 0x4067ef57, 0xc1416e8a, 0xb97a60a7, 0xb7cde429, 0x3b154c65, 0x3f7fffd4),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xc2310c05, 0x400de6b1, 0xc133fbed, 0xbaa7eb9e, 0x3d799813, 0xbaf5665f, 0x3f7f860b),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(142, 341, "Jesse Andersen", "yohan", "JOHANN", 71, 65, 68, 108,
              (53, 52, 55, 56, 30, 44, 45, 46, 47, 48, 49, 50, 51, 0, 15, 5, 2,
               16, 6, 3, 40, 32, 18, 42, 34, 19, 7, 0, 0, 54, 59, 26, 27),
              ((0xc1069e94, 0xc00eee77, 0xbf0fbdb3, 0xbd5f7e16, 0x3f347ac6, 0x3d5f7e13, 0x3f347ac9),
               (0xc1cb3364, 0x406847ea, 0xc1410180, 0xb9103973, 0x3aaf60c9, 0x3b154bcd, 0x3f7fffc5),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xc2312d10, 0x400e3cb4, 0xc132bd12, 0xba9b69dc, 0x3d7f2a8d, 0xbaf46f04, 0x3f7f808c),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(143, 342, "Sartorius", "saioh", "SAIOH", 75, 303, 306, 109,
              (86, 85, 94, 98, 48, 71, 72, 73, 74, 75, 76, 77, 78, 0, 33, 11, 2,
               34, 12, 3, 67, 54, 36, 69, 56, 37, 13, 0, 0, 90, 101, 44, 45),
              ((0xc100a3c0, 0xc0006fb2, 0xbf3f5a99, 0xbd5f7eab, 0x3f347a4c, 0x3d5f7d7e, 0x3f347b43),
               (0xc1cb0b10, 0x4068691e, 0xc14118cc, 0xb8769797, 0x3a14d0f4, 0x3b1542d2, 0x3f7fffd2),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xc2311a48, 0x400e5bed, 0xc1334c81, 0xba90b07d, 0x3d7c04b0, 0xbaf3f752, 0x3f7f83ae),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(144, 343, "Sarina", "mizuchi", "MIZUCHI", 80, 254, 257, 110,
              (67, 66, 76, 77, 29, 53, 54, 55, 56, 57, 58, 59, 60, 0, 14, 6, 2,
               15, 7, 3, 45, 34, 17, 49, 36, 18, 8, 0, 0, 73, 80, 25, 26),
              ((0xc1069e7c, 0xc00eee68, 0xbf0fd55e, 0xbd5f7f28, 0x3f3479c8, 0x3d5f7cb0, 0x3f347bc7),
               (0xc1cb3364, 0x406847ea, 0xc1410180, 0xb9103973, 0x3aaf60c9, 0x3b154bcd, 0x3f7fffc5),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xc2312d10, 0x400e3cb4, 0xc132bd12, 0xba9b69dc, 0x3d7f2a8d, 0xbaf46f04, 0x3f7f808c),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(145, 344, "Bonaparte", "napoleon", "NAPOLEON", 84, 275, 278, 112,
              (75, 0, 0, 0, 43, 67, 68, 69, 70, 71, 72, 73, 74, 0, 14, 5, 2,
               15, 6, 3, 56, 44, 29, 61, 48, 32, 7, 0, 0, 0, 0, 39, 40),
              ((0xc100c750, 0xc01654b1, 0xbee85d8b, 0xbd5f832b, 0x3f347ac2, 0x3d5f8330, 0x3f347ac0),
               (0x4132fee2, 0x419b2830, 0x415f5522, 0x3ebc6518, 0x3e50dd9f, 0xbd828079, 0x3f67ab13),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xc29f9fbe, 0xc2a63df4, 0x3fdc28f6, 0x3e820f4b, 0x3f28ff72, 0x3f28a68d, 0x3e833502),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(146, 345, "Adrian Gecko", "ammon", "AMMON", 88, 141, 144, 113,
              (75, 74, 0, 77, 50, 65, 66, 67, 68, 69, 70, 71, 72, 0, 31, 11, 2,
               32, 12, 3, 61, 52, 35, 63, 54, 36, 13, 0, 0, 76, 78, 46, 47),
              ((0xc1069e95, 0xc00eee68, 0xbf0fbdbc, 0xbd5f7def, 0x3f347ac6, 0x3d5f7dea, 0x3f347ac9),
               (0x404df910, 0x40939500, 0xc14df470, 0x315a8727, 0x80000000, 0x3a768008, 0x3f7ffff9),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xc1747b82, 0x3fdd748e, 0xc1723d3b, 0xbc085298, 0x3c6aa112, 0xb8d6e927, 0x3f7ff703),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(147, 346, "Jim Crocodile Cook", "jim", "JIM", 92, 208, 211, 114,
              (69, 68, 0, 0, 40, 60, 61, 62, 63, 64, 65, 66, 67, 0, 20, 5, 2,
               21, 6, 3, 54, 41, 23, 56, 43, 24, 7, 0, 0, 68, 0, 37, 0),
              ((0xc1069e7c, 0xc00eee68, 0xbf0fd55e, 0xbd5f7f28, 0x3f3479c8, 0x3d5f7cb0, 0x3f347bc7),
               (0x40ee87e7, 0x40a38256, 0xc1327e44, 0x315be6ff, 0x80000000, 0x3a8459e7, 0x3f7ffff7),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xbf7c4456, 0x401a8c4a, 0x40de1bca, 0xba8fbfad, 0x3da12b37, 0xbb4b431f, 0x3f7f3465),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(148, 347, "Axel Brodie", "obrien", "OBRIEN", 97, 282, 285, 115,
              (45, 0, 0, 0, 24, 27, 28, 29, 30, 31, 32, 33, 34, 0, 5, 3, 2,
               10, 8, 7, 38, 37, 36, 44, 43, 42, 13, 0, 0, 0, 0, 16, 17),
              ((0xc117b359, 0xc0151c54, 0xbeb5cd4d, 0xbd4786e5, 0x3f350977, 0x3d464633, 0x3f342558),
               (0x3697a468, 0x4053aa7f, 0xb5ebe186, 0, 0, 0, 0x3f800000),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0x415677d5, 0x40498026, 0x3e955543, 0, 0x80000000, 0x80000000, 0x3f800000),
               (0, 0, 0, 0, 0, 0, 0x3f800000))),
    Character(149, 348, "Professor Viper", "cobra", "COBRA", 101, 176, 179, 116,
              (47, 0, 0, 0, 16, 19, 20, 21, 22, 23, 24, 25, 26, 0, 5, 3, 2,
               10, 8, 7, 38, 37, 36, 46, 45, 44, 13, 0, 0, 0, 0, 27, 28),
              ((0xc10b1123, 0xc01b991b, 0x3c2a1736, 0xbe037b3a, 0x3f32205f, 0x3e03a4a6, 0x3f31e2ca),
               (0xbe26086b, 0x406763df, 0xbc895741, 0, 0, 0, 0x3f800000),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xbf61ea78, 0x3f9b0db6, 0x40a591e8, 0x3b252ff3, 0xbcdb3e25, 0xba0b9bf1, 0x3f7fe84f),
               (0x41374d1e, 0x36fffff6, 0x41707030, 0xbe2b762d, 0xbc12a038, 0xbac5bbf1, 0x3f7c6002))),
    Character(150, 349, "The Supreme King", "haou", "JUDAI", 9, 373, 376, 203,
              (70, 75, 0, 0, 18, 50, 51, 42, 43, 44, 45, 46, 47, 74, 4, 2, 1,
               9, 7, 6, 67, 54, 53, 69, 57, 56, 12, 0, 0, 75, 0, 37, 16),
              ((0xc1101a88, 0xbfdef1de, 0xbe5d4bb5, 0xbbe50f23, 0x3f3502ae, 0x3be50f1f, 0x3f3502b1),
               (0xc10b10a1, 0x40f19dcb, 0x3e35b2e3, 0xbe6c6f39, 0x3f791529, 0x353e6fa9, 0xb62b0192),
               (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
               (0xbedd8c78, 0x40af2517, 0xc1acad0b, 0x3e0a67d6, 0, 0, 0x3f7da69d),
               (0, 0, 0, 0, 0, 0, 0x3f800000)),
              archive="cutin_jyudai03", portrait_variant=2),
)


@dataclass(frozen=True)
class AltCostume:
    char_id: int
    costume: int
    archive: str
    stem: str
    face: str
    portrait_variant: int
    duel_class: int
    tf1_donor: str
    scene_suffix: int
    joints: tuple[int, ...]
    effects: tuple[tuple[int, ...], ...]

# TF3's schoolgirl controller (0x03006974) branches on the student ID,
# with one shared socket table at 0x0308d860.
STUDENT_EFFECTS = (
    (0xc0f96940, 0xc0056e2a, 0xbf3bf952, 0xbd633de7, 0x3f347617, 0x3d633de4, 0x3f34761a),
    (0xc1caee64, 0x406881d0, 0xc14129d6, 0x320fcba6, 0xb0946f1f, 0x3b154bbc, 0x3f7fffd4),
    (0, 0, 0x42300000, 0x3f800000, 0, 0, 0),
    (0xc2310cef, 0x400e729d, 0xc133b617, 0xbbd5125b, 0x3d79bc7f, 0xbac7c906, 0x3f7f849c),
    (0, 0, 0, 0, 0, 0, 0x3f800000),
)
CHARACTERS += (
    Character(152, 351, "Bright", "reika", "", 429, 632, 635, 5801,
              (57, 60, 59, 62, 35, 48, 49, 50, 51, 52, 53, 54, 55, 0, 16,
               5, 2, 17, 6, 3, 44, 37, 19, 46, 38, 21, 7, 0, 0, 61, 64, 26, 27),
              STUDENT_EFFECTS, archive="cutin_da_girl_reika", student_face=10),
    Character(153, 352, "Yuma", "yuma", "", 432, 674, 677, 6201,
              (57, 60, 59, 62, 26, 45, 46, 47, 48, 49, 50, 51, 52, 0, 16,
               5, 2, 17, 6, 3, 41, 36, 19, 43, 37, 21, 7, 0, 0, 61, 64, 27, 28),
              STUDENT_EFFECTS, archive="cutin_da_girl_yuma", student_face=11),
    Character(154, 353, "Cherry", "sakura", "", 435, 660, 663, 6001,
              (57, 60, 59, 62, 35, 45, 46, 47, 48, 49, 50, 51, 52, 0, 16,
               5, 2, 17, 6, 3, 41, 36, 19, 43, 37, 21, 7, 0, 0, 61, 64, 26, 27),
              STUDENT_EFFECTS, archive="cutin_da_girl_sakura", student_face=12),
    Character(155, 354, "Wisteria", "yukino", "", 438, 646, 649, 6101,
              (65, 72, 71, 74, 33, 49, 50, 51, 52, 53, 54, 55, 56, 0, 16,
               5, 2, 17, 6, 3, 45, 36, 19, 47, 37, 21, 7, 0, 0, 73, 76, 26, 27),
              STUDENT_EFFECTS, archive="cutin_da_girl_yukino", student_face=13),
    Character(156, 355, "Kami", "sachiko", "", 441, 618, 621, 5901,
              (61, 66, 65, 68, 33, 50, 51, 52, 53, 54, 55, 56, 57, 0, 16,
               5, 2, 17, 6, 3, 43, 36, 19, 45, 37, 21, 7, 0, 0, 67, 70, 25, 26),
              STUDENT_EFFECTS, archive="cutin_da_girl_sachiko", student_face=14),
)

ALT_COSTUMES = (
    AltCostume(2, 1, "cutin_jyudai02", "jyudai02", "JUDAI", 1, 1, "cutin_jyudai01.ehp", 201,
               (36, 27, 29, 79, 70, 71, 72, 73, 15, 16, 74, 54, 55, 83, 48, 46, 1,
                52, 50, 2, 25, 24, 23, 35, 34, 33, 4, 0, 0, 28, 80, 56, 57),
               STUDENT_EFFECTS),
    AltCostume(3, 1, "cutin_shou02", "shou02", "SYOU", 0, 2, "cutin_shou01.ehp", 102,
               (59, 61, 66, 63, 36, 50, 51, 52, 53, 54, 55, 56, 57, 0, 16, 5, 2,
                17, 6, 3, 46, 40, 19, 48, 41, 21, 7, 0, 0, 62, 65, 25, 26),
               STUDENT_EFFECTS),
    AltCostume(3, 2, "cutin_shou03", "shou03", "SYOU", 2, 3, "cutin_shou01.ehp", 202,
               (55, 56, 58, 59, 35, 47, 48, 49, 50, 51, 52, 53, 54, 0, 15, 5, 2,
                16, 6, 3, 43, 38, 18, 45, 39, 20, 7, 0, 0, 57, 60, 24, 25),
               STUDENT_EFFECTS),
    # TF3 identifies these models as (5, 0) and (20, 0) in the draw controller.
    AltCostume(8, 1, "cutin_ryo02", "ryo02", "RYO", 0, 11, "cutin_ryo01.ehp", 111,
               (73, 72, 75, 76, 48, 63, 64, 65, 66, 67, 68, 69, 70, 0, 33, 13, 2,
                34, 14, 3, 59, 50, 36, 61, 52, 37, 15, 0, 0, 74, 79, 44, 45),
               STUDENT_EFFECTS),
    AltCostume(11, 1, "cutin_fubuki02", "fubuki02", "FUBUKI", 0, 3, "cutin_fubuki01.ehp", 24,
               (79, 82, 81, 84, 72, 64, 65, 66, 67, 68, 69, 70, 71, 0, 28, 5, 2,
                29, 6, 3, 74, 52, 31, 76, 53, 33, 7, 0, 0, 83, 86, 37, 38),
               STUDENT_EFFECTS),
    AltCostume(24, 2, "cutin_rei03", "rei03", "REI", 0, 1, "cutin_rei01.ehp", 107,
               (58, 61, 60, 63, 33, 49, 50, 51, 52, 53, 54, 55, 56, 0, 16, 6, 2,
                17, 7, 3, 45, 36, 19, 47, 38, 21, 8, 0, 0, 62, 65, 29, 30),
               STUDENT_EFFECTS),
    AltCostume(24, 3, "cutin_rei04", "rei04", "REI", 3, 3, "cutin_rei01.ehp", 6301,
               (57, 60, 59, 62, 32, 48, 49, 50, 51, 52, 53, 54, 55, 0, 17, 6, 2,
                18, 7, 3, 44, 35, 20, 46, 37, 21, 8, 0, 0, 61, 64, 28, 29),
               STUDENT_EFFECTS),
    AltCostume(143, 1, "cutin_saioh02", "saioh02", "SAIOH", 1, 3, "cutin_jyudai01.ehp", 148,
               (93, 92, 99, 100, 51, 77, 78, 79, 80, 81, 82, 83, 84, 0, 34, 11, 2,
                35, 12, 3, 73, 55, 37, 75, 57, 38, 13, 0, 0, 98, 103, 45, 46),
               STUDENT_EFFECTS),
)


def duel_character_rows(boot):
    load_offset, = struct.unpack_from("<I", boot, 0x38)
    start = load_offset + 0xA6510
    for row in range(start, start + 174 * 148, 148):
        name, = struct.unpack_from("<I", boot, row + 36)
        if not name:
            continue
        path = load_offset + name
        archive = boot[path:boot.index(b"\0", path)].decode("ascii").lower()
        yield archive, row


def read_duel_characters(boot):
    # TF3 GetCharacterType follows a 148-byte record at 0xA6510 in BOOT.BIN.
    characters = {}
    for archive, row in duel_character_rows(boot):
        group, school = struct.unpack_from("<BB", boot, row + 8)
        category = {2: 1, 0: 2, 1: 3}.get(group)
        if category:
            voice_main, voice_start = struct.unpack_from("<II", boot, row + 0x30)
            characters[archive] = category, school, voice_main, voice_start
    return characters


def read_duel_recipe_lists(boot):
    load_offset, = struct.unpack_from("<I", boot, 0x38)
    # TF3 0x58C80 looks up the recipe range and 0x58D2C selects the costume's starting slot.
    start = load_offset + 0x111F28
    groups = {chara: (first, count) for chara, first, count, _ in
              struct.iter_unpack("<4I", boot[start:start + 126 * 16])}
    start = load_offset + 0x112730
    slots = {(chara, costume): slot for chara, costume, slot in
             struct.iter_unpack("<3I", boot[start:start + 67 * 12])}
    recipes = {}
    for archive, row in duel_character_rows(boot):
        chara, costume = struct.unpack_from("<BB", boot, row)
        if chara not in groups:
            continue
        first, count = groups[chara]
        slot = slots.get((chara, costume), 0)
        stop = min((n for (ch, _), n in slots.items() if ch == chara and slot < n < count),
                   default=count)
        recipes.setdefault(archive, []).extend(range(first + slot, first + stop))
    # The Supreme King reuses Jaden's story default. His Evil HERO recipes end Jaden's range.
    recipes["cutin_jyudai03.ehp"] = [9, 10]
    return recipes


def find_iso_entry(iso_path, target_rel):
    target_u = target_rel.strip("/").upper()
    with open(iso_path, "rb") as f:
        f.seek(16 * 2048)
        pvd = f.read(2048)
        rlbn = struct.unpack_from("<I", pvd[156:190], 2)[0]
        rsz = struct.unpack_from("<I", pvd[156:190], 10)[0]

        def walk(lbn, sz, prefix):
            f.seek(lbn * 2048)
            d = f.read(sz)
            p = 0
            while p < len(d):
                rl = d[p]
                if rl == 0:
                    p = ((p // 2048) + 1) * 2048
                    continue
                el, = struct.unpack_from("<I", d, p + 2)
                es, = struct.unpack_from("<I", d, p + 10)
                fl, nl = d[p + 25], d[p + 32]
                nm = d[p + 33 : p + 33 + nl].decode("ascii", "replace").split(";")[0]
                if nm not in ("\x00", "\x01"):
                    full = f"{prefix}/{nm}" if prefix else nm
                    if fl & 2:
                        hit = walk(el, es, full)
                        if hit:
                            return hit
                    elif full.upper() == target_u:
                        return (el, es)
                p += rl
            return None

        res = walk(rlbn, rsz, "")
    if not res:
        raise RuntimeError(f"Missing {target_rel} in {iso_path}")
    return res


def parse_ehp_offsets(raw):
    cnt, = struct.unpack_from("<I", raw, 12)
    by_off = {}
    ordered = []
    for i in range(cnt):
        noff, doff = struct.unpack_from("<II", raw, 16 + i * 8)
        end = raw.find(b"\x00", noff)
        nm = raw[noff:end].decode("ascii")
        sz, = struct.unpack_from("<I", raw, end + 1)
        by_off[doff] = nm
        ordered.append((nm, raw[doff : doff + sz]))
    return ordered, by_off


def action_family(fname):
    stem = fname[:-7] if fname.endswith(".tmt.gz") else fname
    fam = re.sub(r"\d+$", "", stem)
    if fam.startswith("D_"):
        fam = fam[2:]
    return fam


def damage_motion_map(entries, names_by_offset):
    slots = [names_by_offset.get(off) for (off,) in struct.iter_unpack("<I", entries["all-ptrs.txt"])]
    mapping = {}
    for first, last, donor_variants in (
        (62, 85, (("damage01",), ("damage02",), ("damage03", "damage04"), ("damage05", "damage06"))),
        (50, 59, (("costdamage02",), ("costdamage03",))),
        (246, 260, (("shock01",), ("shock02",))),
    ):
        exact = {name.lower(): name for name in slots[first:last] if name}
        if not exact:
            continue
        # TF3 action 15 skips damage06 (slot 67) when selecting a regular reaction.
        pool = [name for name in exact.values() if name.lower() != "damage06.tmt.gz"] or list(exact.values())
        for index, variants in enumerate(donor_variants):
            for variant in variants:
                name = variant + ".tmt.gz"
                mapping[name] = exact.get(name, pool[index % len(pool)])
    return mapping


def pad_wordstbl_tf3_to_tf1(data, target_cnt=146):
    cnt, toff, sbase = struct.unpack_from("<3I", data, 0)
    if cnt >= target_cnt:
        return data
    old_offs = list(struct.unpack_from(f"<{cnt}I", data, toff))
    # First entry (index 0) in TF3 wordstbl is "" (offset 0) -> reuse offset 0 for padding
    pad_off = old_offs[0] if old_offs else 0
    new_offs = old_offs + [pad_off] * (target_cnt - cnt)
    extra_bytes = (target_cnt - cnt) * 4
    new_sbase = sbase + extra_bytes
    hdr = struct.pack("<4I", target_cnt, toff, new_sbase, 0)[:sbase - toff if toff == 12 else 12]
    # Header is 12 or 16 bytes (usually toff == 12, pad to sbase if sbase > toff + cnt*4)
    out = bytearray()
    out.extend(struct.pack("<3I", target_cnt, toff, new_sbase))
    if toff > 12:
        out.extend(data[12:toff])
    out.extend(struct.pack(f"<{target_cnt}I", *new_offs))
    pre_str_pad = sbase - (toff + cnt * 4)
    if pre_str_pad > 0:
        out.extend(b"\x00" * pre_str_pad)
    out.extend(data[sbase:])
    return bytes(out)


def find_gim_chunk(gim, target_cid):
    p = 16
    while p + 16 <= len(gim):
        cid, _, csz, nxt = struct.unpack_from("<HHII", gim, p)
        if cid == target_cid:
            data_rel = struct.unpack_from("<I", gim, p + 16 + 28)[0]
            data_off = p + 16 + data_rel
            return data_off, p + csz
        if csz == 0:
            break
        p += nxt if cid in (2, 3) else csz
    raise RuntimeError(f"GIM missing chunk 0x{target_cid:04x}")


def build_mini_bu_from_tf3(tf3_face_gim, tf1_mini_template):
    """Copy the first 40x40 portrait from the TF3 atlas into TF1's HUD sprite."""
    src_px_off, src_px_end = find_gim_chunk(tf3_face_gim, 4)
    src_pal_off, src_pal_end = find_gim_chunk(tf3_face_gim, 5)
    dst_px_off, dst_px_end = find_gim_chunk(tf1_mini_template, 4)
    dst_pal_off, dst_pal_end = find_gim_chunk(tf1_mini_template, 5)

    assert src_px_end - src_px_off == 128 * 128
    assert dst_px_end - dst_px_off == 64 * 64
    assert src_pal_end - src_pal_off == 1024
    assert dst_pal_end - dst_pal_off == 1024

    palette = tf3_face_gim[src_pal_off:src_pal_end]
    transparent = next(i for i in range(256) if palette[i * 4 + 3] == 0)
    src_px = gx._unswizzle_8bpp(tf3_face_gim[src_px_off:src_px_end], 128, 128)
    dst_px = bytearray([transparent]) * (64 * 64)
    for y in range(40):
        dst_px[y * 64:y * 64 + 40] = src_px[y * 128:y * 128 + 40]

    out = bytearray(tf1_mini_template)
    out[dst_pal_off:dst_pal_end] = palette
    out[dst_px_off:dst_px_end] = gx._swizzle_8bpp(dst_px, 64, 64)
    return bytes(out)


def cutin_capacity(char):
    if char.guest_id == 137:
        return 1471328  # Exact length of the TF1 donor read.
    return 0x190000 if char.guest_id >= 140 else 0x168000


def student_portrait(iso, face, template):
    # TF3 0x03076338 draws the 51px-wide uniform 16px below the face.
    layers = {}
    for name in ("kao", "karada"):
        addr, size = find_iso_entry(iso, f"PSP_GAME/USRDIR/FIELD/FACEICON/{name}.GIM")
        gim = gx.read_iso_slice(iso, addr, size)
        a, b = find_gim_chunk(gim, 4)
        u, v = find_gim_chunk(gim, 5)
        assert b - a == 256 * 256 and v - u == 1024
        layers[name] = gx._unswizzle_8bpp(gim[a:b], 256, 256), gim[u:v]
    heads, hair = layers["kao"]
    uniforms, palette = layers["karada"]
    colors = {bytes(4): 0}
    pixels = bytearray(64 * 64)
    for y in range(40):
        sy = y * 51 // 40
        for x in range(40):
            sx = x * 51 // 40
            index = heads[(face // 5 * 50 + sy) * 256 + face % 5 * 51 + sx]
            color = hair[(16 * face + index) * 4: (16 * face + index + 1) * 4] if sy < 50 else bytes(4)
            if not color[3] and sy >= 16:
                index = uniforms[(sy - 16) * 256 + 3 * 51 + sx]
                color = palette[index * 4: index * 4 + 4]
            if color[3]:
                pixels[y * 64 + x] = colors.setdefault(color, len(colors))
    assert 2 <= len(colors) <= 256
    out = bytearray(template)
    a, b = find_gim_chunk(out, 4)
    u, v = find_gim_chunk(out, 5)
    out[a:b] = gx._swizzle_8bpp(pixels, 64, 64)
    out[u:v] = b"".join(colors).ljust(1024, b"\0")
    return bytes(out)


def scene_motion(entries, char, action):
    if getattr(char, "student_face", None) is not None and action == "draw":
        motion, = (name for name in entries if re.fullmatch(r"draw\d+\.tmt\.gz", name))
        return motion
    stem = f"{action}{char.scene_suffix}"
    for name in (f"{stem}.tmt.gz", f"{stem}_1.tmt.gz"):
        if name in entries:
            return name
    return next(
        name for name in sorted(entries)
        if re.fullmatch(rf"{re.escape(action)}\d+.*\.tmt\.gz", name) and not name.endswith("-etc.tmt.gz")
    )


# TF3 draw routines 0x03055F2C and 0x03056ED4 schedule these by motion.
DISC_OPEN_FRAME = {106: 283, 108: 208, 115: 226, 203: 190, 206: 450, 5801: 122, 5901: 105}
CUTIN_SOUNDS = {
    "duelStart105": ((105, 0x6233),),
    "duelStart106": ((280, 0x6234),),
    "duelStart107": ((130, 0x6233),),
    "duelStart110": ((150, 0x6234),),
    "duelStart112": ((175, 0x6234),),
    "duelStart113": ((209, 0x6233),),
    "duelStart114": ((93, 0x6232),),
    "duelStart115": ((26, 0x6232), (52, 0x6234)),
    "duelStart116": ((73, 0x6233), (135, 0x6232)),
    "mainSummon01": ((23, 0x6233), (90, 0x6232)),
    "mainSummon03": ((30, 0x6233), (103, 0x6232)),
    "mainSummon04": ((70, 0x6232),),
    "mainSummon09": ((72, 0x6232),),
    "mainSummon1201": ((73, 0x6232),),
    "mainSummon301": ((28, 0x6233), (103, 0x6232)),
    "summon01": ((10, 0x6232),),
}


def convert_cutin(raw1, raw3, tf3_iso, char, out_path, dialogue):
    stem = f"cutin_{char.stem}01"
    char_ptrs = f"{stem}-ptrs.txt"
    char_etc_ptrs = f"{stem}etc-ptrs.txt"
    model_name = f"cutin-chara-{char.stem}01-base.tms"

    ord1, by_off1 = parse_ehp_offsets(raw1)
    m1 = dict(ord1)
    ord3, by_off3 = parse_ehp_offsets(raw3)
    m3 = dict(ord3)
    damage_motions = damage_motion_map(m3, by_off3)

    motions = sorted(k for k in m3 if k.endswith(".tmt.gz") and not k.endswith("-etc.tmt.gz"))
    by_fam = {}
    for fn in motions:
        by_fam.setdefault(action_family(fn), []).append(fn)

    fam_cursor = {}

    def map_tmt_name(tf1_name):
        damage_motion = damage_motions.get(tf1_name.lower())
        if damage_motion:
            return damage_motion
        if tf1_name == "draw02.tmt.gz":
            return scene_motion(m3, char, "draw")
        for action in ("duelStart", "win", "lose"):
            if tf1_name.startswith(action):
                return scene_motion(m3, char, action)
        if tf1_name in m3:
            return tf1_name
        fam = action_family(tf1_name)
        if fam not in by_fam:
            alias = {
                "fieldMagic": "fieldInvoke",
                "mainFieldInvoke": "fieldInvoke",
                "mainHandInvoke": "handInvoke",
                "mainSummon": "summon",
                "mainAttack": "attack",
            }.get(fam, "posture")
            counterpart = alias + tf1_name[len(fam):]
            if char.student_face is not None and counterpart in m3:
                return counterpart
            fam = alias if alias in by_fam else "posture"
        pool = by_fam[fam]
        idx = fam_cursor.get(fam, 0)
        fam_cursor[fam] = idx + 1
        return pool[idx % len(pool)]

    def build_slot_map(ptrs_bytes):
        slots = struct.unpack_from(f"<{len(ptrs_bytes)//4}I", ptrs_bytes, 0)
        mapping = {}
        for i, off in enumerate(slots):
            if off == 0 or off == 0xFFFFFFFF:
                mapping[i] = off
            else:
                mapping[i] = map_tmt_name(by_off1[off])
        return mapping

    all_slots = build_slot_map(m1["all-ptrs.txt"])
    char_slots = build_slot_map(m1["cutin_jyudai01-ptrs.txt"])

    entries = {k: v for k, v in m3.items() if not k.endswith("-ptrs.txt")}
    entries[model_name] = entries.pop("cutin-chara-base.tms")
    entries.setdefault("card_side.gim", m1["card_side.gim"])
    disc = next(v for k, v in entries.items() if k in ("duel_disc.gim", "duel_disc_01.gim"))
    for name in ("duel_disc.gim", "duel_disc_02.gim", "duel_disc_drk.gim"):
        entries.setdefault(name, disc)
    template_face = m1["mini_bu_002.gim"]
    if char.student_face is None:
        lf, sf = find_iso_entry(tf3_iso, f"PSP_GAME/USRDIR/FIELD/FACEICON/MINI_BUP_{char.face}_{char.portrait_variant}.GIM")
        portrait = build_mini_bu_from_tf3(gx.read_iso_slice(tf3_iso, lf, sf), template_face)
    else:
        portrait = student_portrait(tf3_iso, char.student_face, template_face)
    entries["mini_bu_002.gim"] = portrait
    # Keep TF1's 864-byte voice ID remap table so modduel_draw indexes validly
    entries["chr_voiceidchgtbl.bin"] = m1["chr_voiceidchgtbl.bin"]

    for lang_suf in ("e", "f", "g", "i", "j", "s"):
        wk = f"chr_wordstbl_{lang_suf}.bin"
        if wk in dialogue:
            entries[wk] = pad_wordstbl_tf3_to_tf1(dialogue[wk], 146)

    # Zero-initialized ptr placeholders with exact TF1 sizes
    entries["_info-ptrs.txt"] = b"\x00" * 16
    entries["_kao-ptrs.txt"] = b"\x00" * 8
    entries["all-ptrs.txt"] = b"\x00" * len(m1["all-ptrs.txt"])
    entries["alletc-ptrs.txt"] = b"\x00" * len(m1["alletc-ptrs.txt"])
    entries[char_ptrs] = b"\x00" * len(m1["cutin_jyudai01-ptrs.txt"])
    entries[char_etc_ptrs] = b"\x00" * len(m1["cutin_jyudai01etc-ptrs.txt"])

    ordered_names = sorted(entries.keys(), key=str.lower)
    pass1 = gx.build_ehp([(nm, entries[nm]) for nm in ordered_names])
    _, by_off_p1 = parse_ehp_offsets(pass1)
    off_of = {nm: off for off, nm in by_off_p1.items()}

    def pack_ptrs(slots_dict, count, etc=False):
        out = []
        for i in range(count):
            val = slots_dict[i]
            if isinstance(val, int):
                out.append(val)
            else:
                target = val.replace(".tmt.gz", "-etc.tmt.gz") if etc else val
                out.append(off_of[target] if target in off_of else 0)
        return struct.pack(f"<{count}I", *out)

    entries["_info-ptrs.txt"] = struct.pack(
        "<4I",
        off_of[model_name],
        off_of[char_ptrs],
        off_of[char_etc_ptrs],
        0xFFFFFFFF,
    )
    entries["_kao-ptrs.txt"] = struct.pack("<2I", off_of["mini_bu_002.gim"], 0xFFFFFFFF)
    entries["all-ptrs.txt"] = pack_ptrs(all_slots, len(m1["all-ptrs.txt"]) // 4, etc=False)
    entries["alletc-ptrs.txt"] = pack_ptrs(all_slots, len(m1["alletc-ptrs.txt"]) // 4, etc=True)
    entries[char_ptrs] = pack_ptrs(
        char_slots, len(m1["cutin_jyudai01-ptrs.txt"]) // 4, etc=False
    )
    entries[char_etc_ptrs] = pack_ptrs(
        char_slots, len(m1["cutin_jyudai01etc-ptrs.txt"]) // 4, etc=True
    )

    final_ehp = gx.build_ehp([(nm, entries[nm]) for nm in ordered_names])
    _, by_off_p2 = parse_ehp_offsets(final_ehp)
    off_of2 = {nm: off for off, nm in by_off_p2.items()}
    assert off_of2 == off_of, "Repacked EHP subfile offsets shifted unexpectedly"

    capacity = cutin_capacity(char)
    if len(final_ehp) > capacity:
        raise RuntimeError(f"{stem}.ehp ({len(final_ehp)} B) exceeds the {capacity} B cut-in buffer")
    if char.guest_id == 137:
        final_ehp = final_ehp.ljust(capacity, b"\x00")
    with open(out_path, "wb") as f:
        f.write(final_ehp)
    write_portrait_gim(entries["mini_bu_002.gim"], out_path)
    sounds = [
        (base + slot, frame, sound)
        for base, slots in ((0, all_slots), (0x1000, char_slots))
        for slot, motion in slots.items()
        if isinstance(motion, str)
        for frame, sound in CUTIN_SOUNDS.get(motion.removesuffix(".tmt.gz"), ())
    ]
    return len(final_ehp), sounds


def write_portrait_gim(portrait, out_path):
    # Selection draws this GIM directly, without the duel HUD's CLUT setup.
    pixels_start, pixels_end = find_gim_chunk(portrait, 4)
    palette_start, palette_end = find_gim_chunk(portrait, 5)
    indices = gx._unswizzle_8bpp(portrait[pixels_start:pixels_end], 64, 64)
    palette = portrait[palette_start:palette_end]
    rgba = b"".join(palette[index * 4:index * 4 + 4] for index in indices)
    image_start = pixels_start - 80
    image = bytearray(portrait[image_start:pixels_start])
    struct.pack_into("<II", image, 4, 80 + len(rgba), 80 + len(rgba))
    struct.pack_into("<HH", image, 20, 3, 0)  # RGBA8888, linear.
    struct.pack_into("<H", image, 28, 32)
    struct.pack_into("<I", image, 48, 64 + len(rgba))
    selected = bytearray(portrait[:48]) + image + rgba
    struct.pack_into("<I", selected, 20, len(selected) - 16)
    struct.pack_into("<I", selected, 36, len(selected) - 32)
    assert len(selected) < 0x5000
    with open(out_path.removesuffix(".ehp") + "_portrait.gim", "wb") as f:
        f.write(selected)


def convert_alt_cutin(raw1, raw3, tf3_iso, alt, out_path):
    ord1, by_off1 = parse_ehp_offsets(raw1)
    m1 = dict(ord1)
    ord3, by_off3 = parse_ehp_offsets(raw3)
    m3 = dict(ord3)
    damage_motions = damage_motion_map(m3, by_off3)
    info_vals = struct.unpack_from(f"<{len(m1['_info-ptrs.txt']) // 4}I", m1["_info-ptrs.txt"])
    kao_off, _ = struct.unpack_from("<2I", m1["_kao-ptrs.txt"])
    kao_name = by_off1[kao_off]
    has_char_ptrs = len(info_vals) == 4
    if has_char_ptrs:
        donor_ptrs = by_off1[info_vals[1]]
        donor_etc_ptrs = by_off1[info_vals[2]]
    char_ptrs = f"cutin_{alt.stem}-ptrs.txt"
    char_etc_ptrs = f"cutin_{alt.stem}etc-ptrs.txt"
    model_name = f"cutin-chara-{alt.stem}-base.tms"

    motions = sorted(k for k in m3 if k.endswith(".tmt.gz") and not k.endswith("-etc.tmt.gz"))
    by_fam = {}
    for fn in motions:
        by_fam.setdefault(action_family(fn), []).append(fn)
    fam_cursor = {}

    def map_tmt_name(tf1_name):
        damage_motion = damage_motions.get(tf1_name.lower())
        if damage_motion:
            return damage_motion
        if tf1_name.startswith("draw"):
            return scene_motion(m3, alt, "draw")
        for action in ("duelStart", "win", "lose"):
            if tf1_name.startswith(action):
                return scene_motion(m3, alt, action)
        if tf1_name in m3:
            return tf1_name
        fam = action_family(tf1_name)
        if fam not in by_fam:
            alias = {
                "fieldMagic": "fieldInvoke",
                "mainFieldInvoke": "fieldInvoke",
                "mainHandInvoke": "handInvoke",
                "mainSummon": "summon",
                "mainAttack": "attack",
            }.get(fam, "posture")
            fam = alias if alias in by_fam else "posture"
        pool = by_fam[fam]
        idx = fam_cursor.get(fam, 0)
        fam_cursor[fam] = idx + 1
        return pool[idx % len(pool)]

    def build_slot_map(ptrs_bytes):
        slots = struct.unpack_from(f"<{len(ptrs_bytes)//4}I", ptrs_bytes, 0)
        mapping = {}
        for i, off in enumerate(slots):
            mapping[i] = off if off in (0, 0xFFFFFFFF) else map_tmt_name(by_off1[off])
        return mapping

    all_slots = build_slot_map(m1["all-ptrs.txt"])
    char_slots = build_slot_map(m1[donor_ptrs]) if has_char_ptrs else {}

    entries = {k: v for k, v in m3.items() if not k.endswith("-ptrs.txt")}
    entries[model_name] = entries.pop("cutin-chara-base.tms")
    entries.setdefault("card_side.gim", m1["card_side.gim"])
    disc = next(v for k, v in entries.items() if k in ("duel_disc.gim", "duel_disc_01.gim"))
    for name in ("duel_disc.gim", "duel_disc_02.gim", "duel_disc_drk.gim"):
        entries.setdefault(name, disc)
    lf, sf = find_iso_entry(tf3_iso, f"PSP_GAME/USRDIR/FIELD/FACEICON/MINI_BUP_{alt.face}_{alt.portrait_variant}.GIM")
    portrait = build_mini_bu_from_tf3(gx.read_iso_slice(tf3_iso, lf, sf), m1[kao_name])
    entries[kao_name] = portrait
    entries["chr_voiceidchgtbl.bin"] = m1["chr_voiceidchgtbl.bin"]
    for name in entries:
        if name.startswith("chr_wordstbl_") and name.endswith(".bin"):
            entries[name] = pad_wordstbl_tf3_to_tf1(entries[name])

    entries["_info-ptrs.txt"] = b"\x00" * len(m1["_info-ptrs.txt"])
    entries["_kao-ptrs.txt"] = b"\x00" * 8
    entries["all-ptrs.txt"] = b"\x00" * len(m1["all-ptrs.txt"])
    entries["alletc-ptrs.txt"] = b"\x00" * len(m1["alletc-ptrs.txt"])
    if has_char_ptrs:
        entries[char_ptrs] = b"\x00" * len(m1[donor_ptrs])
        entries[char_etc_ptrs] = b"\x00" * len(m1[donor_etc_ptrs])

    ordered_names = sorted(entries.keys(), key=str.lower)
    pass1 = gx.build_ehp([(nm, entries[nm]) for nm in ordered_names])
    _, by_off_p1 = parse_ehp_offsets(pass1)
    off_of = {nm: off for off, nm in by_off_p1.items()}

    def pack_ptrs(slots_dict, count, etc=False):
        out = []
        for i in range(count):
            val = slots_dict[i]
            if isinstance(val, int):
                out.append(val)
            else:
                target = val.replace(".tmt.gz", "-etc.tmt.gz") if etc else val
                out.append(off_of[target] if target in off_of else 0)
        return struct.pack(f"<{count}I", *out)

    if has_char_ptrs:
        entries["_info-ptrs.txt"] = struct.pack("<4I", off_of[model_name], off_of[char_ptrs], off_of[char_etc_ptrs], 0xFFFFFFFF)
        entries[char_ptrs] = pack_ptrs(char_slots, len(m1[donor_ptrs]) // 4, etc=False)
        entries[char_etc_ptrs] = pack_ptrs(char_slots, len(m1[donor_etc_ptrs]) // 4, etc=True)
    else:
        entries["_info-ptrs.txt"] = struct.pack("<2I", off_of[model_name], 0xFFFFFFFF)
    entries["_kao-ptrs.txt"] = struct.pack("<2I", off_of[kao_name], 0xFFFFFFFF)
    entries["all-ptrs.txt"] = pack_ptrs(all_slots, len(m1["all-ptrs.txt"]) // 4, etc=False)
    entries["alletc-ptrs.txt"] = pack_ptrs(all_slots, len(m1["alletc-ptrs.txt"]) // 4, etc=True)

    final_ehp = gx.build_ehp([(nm, entries[nm]) for nm in ordered_names])
    _, by_off_p2 = parse_ehp_offsets(final_ehp)
    assert {nm: off for off, nm in by_off_p2.items()} == off_of
    if len(final_ehp) > 0x190000:
        raise RuntimeError(f"{alt.archive}.ehp ({len(final_ehp)} B) exceeds 0x190000")
    with open(out_path, "wb") as f:
        f.write(final_ehp)
    write_portrait_gim(portrait, out_path)
    return len(final_ehp)


def read_recipes(gx_data_dir):
    boot_path = os.path.join(gx_data_dir, "tf3_BOOT.BIN")
    id_map_path = os.path.join(gx_data_dir, "gx_id_map.h")

    txt = open(id_map_path, "r", encoding="utf-8").read()
    m = re.search(
        r"g_gx_tf3_to_tf1_kid\s*\[[^\]]+\]\s*=\s*\{([^}]+)\}", txt, re.DOTALL
    )
    tf3_to_tf1 = [int(x) for x in re.findall(r"\d+", m.group(1))]

    boot = open(boot_path, "rb").read()
    ehp_pos = boot.find(b"EHP\x03")
    while ehp_pos != -1:
        sz, _, cnt = struct.unpack_from("<3I", boot, ehp_pos + 4)
        if cnt > 100:
            ents = dict(gx.parse_ehp(boot[ehp_pos : ehp_pos + sz]))
            if "recipe_name_e.bin" in ents and "RCP205.ydc" in ents:
                return ents, tf3_to_tf1
        ehp_pos = boot.find(b"EHP\x03", ehp_pos + 4)
    raise RuntimeError("Could not locate the TF3 recipe archive in tf3_BOOT.BIN")

def convert_recipe(archive, id_map, recipe_id):
    key = f"RCP{recipe_id:03}.ydc"
    recipe = archive[key]
    out = bytearray(recipe[:8])
    offset = 8
    for lo, hi in ((40, 80), (0, 15), (0, 15)):
        count, = struct.unpack_from("<H", recipe, offset)
        cards = struct.unpack_from(f"<{count}H", recipe, offset + 2)
        offset += 2 + 2 * count
        mapped = [id_map[kid] for kid in cards if kid < len(id_map) and id_map[kid]]
        if not lo <= len(mapped) <= hi:
            print(f"Skipping {key}: {len(mapped)} cards after applying the Pure GX map")
            return None
        if len(mapped) != count:
            print(f"{key}: filtered {count - len(mapped)} cards outside Pure GX")
        out.extend(struct.pack(f"<{len(mapped)+1}H", len(mapped), *mapped))
    if offset != len(recipe):
        raise RuntimeError(f"{key}: unexpected bytes after the side deck")
    names = archive["recipe_name_e.bin"]
    count, offsets, data = struct.unpack_from("<III", names)
    if recipe_id >= count:
        raise RuntimeError(f"{key}: missing English recipe name")
    start = data + struct.unpack_from("<I", names, offsets + 4 * recipe_id)[0]
    name = names[start:].decode("utf-16-le").split("\0", 1)[0]
    return out, name


DUEL_CUES = {
    2: 1,    # turn start
    3: 24,   # draw
    4: 122,  # set spell or trap
    5: 37, 21: 37,        # activate from hand
    6: 31, 7: 31, 20: 31, # activate on the field
    8: 125,  # set monster
    9: 75, 10: 75, 22: 75, 23: 75, # summon
    11: 106, 19: 106,     # attack
    12: 128, # end turn
    13: 131, # damage
    14: 137, # heavy damage
    15: 136, # effect damage
    24: 143, # shock
}

SCENE_ACTIONS = {1: "duelStart", 16: "win", 17: "lose", 18: "draw"}
ALT_COMBAT_CUE_BASE = 32

# Display names based on the contents of each original TF3 recipe.
TF3_RECIPE_NAMES = {
    1: ("Divine Neos", "Neos Divino"),
    2: ("Rainbow Neos", "Neos Arco-Íris"),
    3: ("Wrath of Neos", "Ira de Neos"),
    4: ("Grand Neos", "Neos Grandioso"),
    9: ("Dark Fusion", "Fusão Sombria"),
    10: ("Gaia and the Monarchs", "Gaia e os Monarcas"),
    11: ("Vehicroid Fleet", "Frota Veicroid"),
    12: ("Carrierroid Fleet", "Frota de Transporte"),
    13: ("Cyberdark Dragons", "Dragões Cybersombrios"),
    14: ("Jumbo Drill", "Broca Jumbo"),
    15: ("Vehicroid Rescue", "Resgate Veicroid"),
    16: ("Stealth Union", "União Furtiva"),
    29: ("Cyberdark Impact", "Impacto Cybersombrio"),
    30: ("Cyberdark Chimeratech", "Quimera Cybersombria"),
    31: ("Cyber Dragon Legacy", "Legado Cyber"),
    32: ("Cyberdark Assault", "Ataque Cybersombrio"),
    37: ("Lightsworn Judgment", "Julgamento Luminoso"),
    38: ("Realm of Light", "Reino da Luz"),
    39: ("Judgment Dragon", "Dragão do Julgamento"),
    40: ("Lightsworn Plasma", "Luz e Plasma"),
    63: ("Jurassic World", "Mundo Jurássico"),
    64: ("Jurassic Egg", "Ovo Jurássico"),
    65: ("Ultimate Tyranno", "Tirano Supremo"),
    66: ("Tyranno Infinity", "Tirano Infinito"),
    67: ("Destiny Heroes", "Heróis do Destino"),
    68: ("Clock Tower Prison", "Prisão do Relógio"),
    69: ("Destiny End Dragoon", "Fim do Destino"),
    70: ("Dimensional Dogma", "Dogma Dimensional"),
    71: ("Rainbow Dragon", "Dragão Arco-Íris"),
    72: ("Rainbow Ruins", "Ruínas do Arco-Íris"),
    73: ("Rainbow Dark Dragon", "Arco-Íris das Trevas"),
    74: ("Crystal Hamon", "Hamon Cristalino"),
    75: ("Dark Arcana Force", "Força Arcana Sombria"),
    76: ("Arcana Barrier", "Barreira Arcana"),
    77: ("Light Arcana Force", "Força Arcana da Luz"),
    78: ("Arcana of Valhalla", "Valhalla Arcano"),
    79: ("The World and the Lotus", "O Mundo e a Lótus"),
    80: ("Monarchs of Darkness", "Monarcas das Trevas"),
    81: ("Infinite Fiend Mirror", "Espelho Infinito"),
    82: ("Caius and Kuraz", "Caius e Kuraz"),
    83: ("D.D. Monarchs", "Monarcas D.D."),
    84: ("Toy Empire", "Império de Brinquedo"),
    85: ("Toy Trap Holes", "Armadilhas de Brinquedo"),
    86: ("Toy Coronation", "Coroa de Brinquedo"),
    87: ("Toy Time Seal", "Brinquedos do Tempo"),
    88: ("Eye of the Typhoon", "Olho do Tufão"),
    89: ("Cloudian Squall", "Tempestade de Nuvens"),
    90: ("Forbidden Exodius", "Exodius Proibido"),
    91: ("Exodia and the Beasts", "Exodia e as Feras"),
    92: ("Fossil Fusion", "Fusão Fóssil"),
    93: ("Acidic Downpour", "Chuva Ácida"),
    94: ("Fossil Gaia", "Gaia Fóssil"),
    95: ("Rock Bombardment", "Bombardeio Rochoso"),
    96: ("Fossil Gadgets", "Aparelhos e Fósseis"),
    97: ("Volcanic Doomfire", "Inferno Vulcânico"),
    98: ("Blaze Accelerator", "Acelerador de Chamas"),
    99: ("Volcanic Queen", "Rainha Vulcânica"),
    100: ("Volcanic Golems", "Golems Vulcânicos"),
    101: ("Rise of Vennominaga", "Ascensão de Vennominaga"),
    102: ("Venom Swamp", "Pântano Venenoso"),
    103: ("Snake Rain", "Chuva de Serpentes"),
    104: ("Ananta the Evil Dragon", "Dragão Ananta"),
    110: ("Barbaros's Army", "Exército de Barbaros"),
    205: ("Yubel's Nightmare", "Pesadelo de Yubel"),
    206: ("Terror Incarnate", "Terror Encarnado"),
    207: ("Yubel and Nephthys", "Yubel e Nephthys"),
    208: ("Final Countdown", "Contagem Final"),
    209: ("The Dark Creator", "Criador das Trevas"),
    210: ("Dimensional Darkness", "Trevas Dimensionais"),
    211: ("Dark World Reign", "Reino do Mundo Negro"),
    212: ("Dark World Discard", "Descarte do Mundo Negro"),
    213: ("Clear World", "Mundo Transparente"),
    214: ("Clear Dimension", "Dimensão Transparente"),
    215: ("Clear Field Barrier", "Barreira Transparente"),
    216: ("Clear Chaos", "Caos Transparente"),
    429: ("Chain Burn", "Corrente de Dano"),
    430: ("Blast Spheres", "Esferas Explosivas"),
    431: ("Germ Burn", "Germes Explosivos"),
    432: ("D.D. Warriors", "Guerreiros D.D."),
    433: ("Zeta's Warriors", "Guerreiros de Zeta"),
    434: ("D.D. Plasma", "Plasma D.D."),
    435: ("Sphinx Guard", "Guarda das Esfinges"),
    436: ("Beasts and Sphinxes", "Feras e Esfinges"),
    438: ("Titan Tributes", "Tributo dos Titãs"),
    439: ("Parshath's Tribute", "Tributo de Parshath"),
    440: ("Cyber-Stein Fusions", "Fusões de Cyber-Stein"),
    441: ("Abyssal Sharks", "Tubarões do Abismo"),
    442: ("A Legendary Ocean", "Oceano Lendário"),
    443: ("King Coelacanth", "Rei Celacanto"),
}


def recipe_name_literal(name):
    if not name.isprintable() or len(name) > 31:
        raise ValueError(f"{name!r}: invalid Free Duel recipe name")
    # The host widens each Latin-1 byte to a guest UTF-16 code unit.
    return "".join(chr(b) if b < 128 else f"\\{b:03o}"
                   for b in json.dumps(name, ensure_ascii=False).encode("latin-1"))

# ZAKOV student banks use 52 combat cues, with three consecutive mood segments.
STUDENT_DUEL_CUES = {
    2: 1, 3: 6, 4: 38, 5: 12, 21: 12, 6: 10, 7: 10, 20: 10, 8: 41,
    9: 29, 10: 28, 22: 28, 23: 28, 11: 34, 19: 34, 12: 44,
    13: 45, 14: 47, 15: 49, 24: 46,
}


def scene_voice_actions(voice_start):
    return {action: (voice_start + i, 0) for i, action in enumerate(SCENE_ACTIONS)}


def alt_voice_actions(voice_main, voice_start, dialogue):
    start, end = struct.unpack_from("<II", dialogue["chr_voiceidchgtbl.bin"])
    cue_count = (end - start) // 2
    actions = {action: (voice_main, cue) for action, cue in DUEL_CUES.items()}
    actions.update({ALT_COMBAT_CUE_BASE + cue: (voice_main, cue) for cue in range(cue_count)})
    actions.update(scene_voice_actions(voice_start))
    return actions


def voice_actions(char):
    cues = STUDENT_DUEL_CUES if char.student_face is not None else DUEL_CUES
    actions = {action: (char.voice_main, cue) for action, cue in cues.items()}
    actions.update(scene_voice_actions(char.voice_start))
    return actions


def scene_voice_timing(raw, char, triggers):
    entries, names = parse_ehp_offsets(raw)
    entries = dict(entries)
    slots = {names[off]: slot for slot, (off,) in enumerate(struct.iter_unpack("<I", entries["all-ptrs.txt"]))
             if off in names}
    return {action: triggers[slots[scene_motion(entries, char, stem)]]
            for action, stem in SCENE_ACTIONS.items()}


def voice_subtitle_indices(name, dialogue, actions, voice_main, voice_start):
    table = dialogue["chr_voiceidchgtbl.bin"]
    lines = [0] * (max(actions) + 1)
    for action, (bank, slot) in actions.items():
        segment = 0 if bank == voice_main else (bank - voice_start + 3)
        start, end = struct.unpack_from("<II", table, 4 * segment)
        if start + 2 * (slot + 1) > end:
            raise RuntimeError(f"{name}: subtitle cue {segment}/{slot} out of bounds")
        lines[action], = struct.unpack_from("<H", table, start + 2 * slot)
    word_count, = struct.unpack_from("<I", dialogue["chr_wordstbl_e.bin"])
    if max(lines) >= word_count:
        raise ValueError(f"{name}: voice cue references a missing subtitle")
    return lines


def _read_tf3_voice_triggers(tf3_iso):
    try:
        lbn, sz = find_iso_entry(tf3_iso, "PSP_GAME/USRDIR/gmodule/rel_duel_draw.prx")
    except Exception:
        return {}
    with open(tf3_iso, "rb") as f:
        f.seek(lbn * 2048)
        prx = f.read(sz)
    pat = struct.pack("<3I", 8, 0xFFFFD8F2, 0xFFFFD8F1)
    off = prx.find(pat)
    if off < 4:
        return {}
    triggers = {}
    p = off - 4
    while p + 36 <= len(prx):
        vals = struct.unpack_from("<9I", prx, p)
        if vals[0] >= 2000 or vals[1] >= 1000:
            break
        if 0xFFFFD8F2 not in vals[2:] and 0xFFFFD8F1 not in vals[2:]:
            break
        triggers[vals[0]] = vals[1]
        p += 36
    return triggers


def _read_voice_banks(iso_path, need_banks):
    try:
        snd_lbn, snd_sz = find_iso_entry(iso_path, "PSP_GAME/USRDIR/SND/PSP_SNDDAT.BIN")
    except Exception:
        return {}
    banks = {}
    end_off = (snd_lbn * 2048) + snd_sz
    with open(iso_path, "rb") as f:
        pos = snd_lbn * 2048
        while pos < end_off and len(banks) < len(need_banks):
            f.seek(pos)
            hdr = f.read(16)
            if len(hdr) < 16 or hdr[:2] != b"SP":
                break
            bid, span, _ = struct.unpack_from("<HII", hdr, 2)
            if span == 0:
                break
            if bid in need_banks:
                f.seek(pos)
                banks[bid] = f.read(span)
            pos += span
    return banks


def _read_cue_riff(banks, bank_id, slot):
    raw = banks.get(bank_id)
    if not raw or len(raw) < 0x30:
        return b""
    data_off, = struct.unpack_from("<I", raw, 12)
    nslots = (data_off - 0x30) // 32
    if slot < 0 or slot >= nslots:
        return b""
    rel_off, = struct.unpack_from("<I", raw, 0x30 + slot * 32 + 8)
    p = data_off + rel_off
    if p + 8 > len(raw):
        return b""
    sz, = struct.unpack_from("<I", raw, p)
    if p + 4 + sz > len(raw) or raw[p + 4 : p + 8] != b"RIFF":
        return b""
    return raw[p + 4 : p + 4 + sz]


def _bank_block_align(banks, bank_id, slot=1):
    riff = _read_cue_riff(banks, bank_id, slot)
    if len(riff) < 12 or riff[:4] != b"RIFF" or riff[8:12] != b"WAVE":
        return 0
    pos = 12
    while pos + 8 <= len(riff):
        cid = riff[pos : pos + 4]
        csz, = struct.unpack_from("<I", riff, pos + 4)
        if cid == b"fmt " and pos + 8 + 14 <= len(riff) and csz >= 14:
            return struct.unpack_from("<H", riff, pos + 8 + 12)[0]
        pos += 8 + ((csz + 1) & ~1)
    return 0


def find_voice_banks(tf3_iso, voice_iso, characters):
    required = {bank for char in CHARACTERS for bank, _ in voice_actions(char).values()}
    alt_banks = set()
    for alt in ALT_COSTUMES:
        _, _, main, scene = characters[alt.archive + ".ehp"]
        alt_banks.add(main)
        alt_banks.update(range(scene, scene + len(SCENE_ACTIONS)))
    required.update(alt_banks)
    original = os.path.abspath(tf3_iso)
    candidates = [voice_iso] if voice_iso else [original] + [
        os.path.join(os.path.dirname(original), filename)
        for filename in sorted(os.listdir(os.path.dirname(original)))
        if filename.lower().endswith(".iso") and filename != os.path.basename(original)
    ]
    for candidate in candidates:
        banks = _read_voice_banks(candidate, required)
        if (required <= banks.keys()
                and all(_bank_block_align(banks, c.voice_main) >= 240 for c in CHARACTERS)
                and all(_bank_block_align(banks, bank, 0) >= 240 for bank in alt_banks)):
            print(f"Using Japanese voices from {candidate}")
            return banks
    if voice_iso:
        raise ValueError(f"Missing TF3 Japanese voice banks in the selected ISO: {voice_iso}")
    print("Japanese voice banks unavailable. Cut-ins will use subtitles.")
    return {}


def write_voice(actions, banks, timing, out_path):
    max_action = max(actions) + 1
    hdr_size = 8 + max_action * 12
    blob = bytearray()
    dedup = {}
    entries = []
    for action in range(max_action):
        spec = actions.get(action)
        if not spec:
            entries.append((0, 0, 8))
            continue
        trig = timing.get(action, 8)
        if spec not in dedup:
            riff = _read_cue_riff(banks, *spec)
            if not riff:
                if banks:
                    raise RuntimeError(f"{out_path}: missing voice clip {spec}")
                dedup[spec] = (0, 0)
            else:
                while len(blob) & 3:
                    blob.append(0)
                off = hdr_size + len(blob)
                blob.extend(riff)
                dedup[spec] = (off, len(riff))
        off, sz = dedup[spec]
        entries.append((off, sz, trig))

    out = bytearray()
    out.extend(b"YVB2")
    out.extend(struct.pack("<I", max_action))
    for off, sz, trig in entries:
        out.extend(struct.pack("<III", off, sz, trig))
    out.extend(blob)

    with open(out_path, "wb") as f:
        f.write(out)
    return len(out), sum(1 for _, sz, _ in entries if sz > 0)


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf1-iso", required=True)
    ap.add_argument("--tf3-iso", required=True)
    ap.add_argument("--tf3-voice-iso", default=None)
    ap.add_argument("--gx-data-dir", default=os.path.join(root, "build", "gx_data"))
    args = ap.parse_args()

    os.makedirs(args.gx_data_dir, exist_ok=True)
    addr, size = find_iso_entry(args.tf1_iso, "PSP_GAME/USRDIR/DUEL/CUTIN_JYUDAI01.EHP")
    template = gx.read_iso_slice(args.tf1_iso, addr, size)
    recipes, id_map = read_recipes(args.gx_data_dir)
    with open(os.path.join(args.gx_data_dir, "tf3_BOOT.BIN"), "rb") as boot:
        tf3_boot = boot.read()
    characters = read_duel_characters(tf3_boot)
    recipe_lists = read_duel_recipe_lists(tf3_boot)
    load_offset, = struct.unpack_from("<I", tf3_boot, 0x38)
    recipe_ranks = struct.unpack_from("<462H", tf3_boot, load_offset + 0x1103F0)
    triggers = _read_tf3_voice_triggers(args.tf3_iso)
    banks = find_voice_banks(args.tf3_iso, args.tf3_voice_iso, characters)
    arrays = []
    entries = []
    assert len({c.guest_id for c in CHARACTERS}) == len(CHARACTERS)
    assert len({c.guest_recipe for c in CHARACTERS}) == len(CHARACTERS)
    assert max(c.guest_id for c in CHARACTERS) < 157  # Free Duel list extent.

    owners = {char.cutin: char.guest_id for char in CHARACTERS}
    owners.update({alt.archive: alt.char_id for alt in ALT_COSTUMES})
    # TF1 reserves 351..354 for synthetic and player-owned decks.
    saved_ids = {char.tf3_recipe: char.guest_recipe for char in CHARACTERS if char.guest_recipe < 351}
    next_id = 355
    recipe_ids = {}
    recipe_entries = []
    allocated_ids = {}
    for cutin, owner in owners.items():
        recipe_ids[cutin] = []
        for tf3_id in dict.fromkeys(recipe_lists[cutin + ".ehp"]):
            if tf3_id in allocated_ids:
                recipe_ids[cutin].append(allocated_ids[tf3_id])
                continue
            parsed = convert_recipe(recipes, id_map, tf3_id)
            if parsed is None:
                if not recipe_ids[cutin]:
                    raise ValueError(f"{cutin}: starting recipe is outside Pure GX")
                continue
            guest_id = saved_ids.get(tf3_id)
            if guest_id is None:
                guest_id = next_id
                next_id += 1
            deck, name = parsed
            name, name_ptbr = TF3_RECIPE_NAMES.get(tf3_id, (name, None))
            rank = recipe_ranks[tf3_id]
            if not rank:
                raise ValueError(f"RCP{tf3_id:03}: missing TF3 Free Duel rank")
            symbol = f"g_gx_deck_{tf3_id}"
            rows = [", ".join(f"0x{byte:02x}" for byte in deck[i:i+12]) for i in range(0, len(deck), 12)]
            arrays.append(f"static const uint8_t {symbol}[] = {{\n    " + ",\n    ".join(rows) + "\n};\n")
            ptbr = recipe_name_literal(name_ptbr) if name_ptbr else "NULL"
            recipe_entries.append(f"    {{{guest_id}, {owner}, {rank}, {recipe_name_literal(name)}, {ptbr}, {symbol}, sizeof {symbol}}},\n")
            recipe_ids[cutin].append(guest_id)
            allocated_ids[tf3_id] = guest_id
        if not 1 <= len(recipe_ids[cutin]) <= 6:
            raise ValueError(f"{cutin}: recipe list does not fit the TF1 Free Duel menu")
    if next_id > 512:
        raise ValueError("Imported recipe IDs exceed the TF1 recipe field")

    for char in CHARACTERS:
        cutin_name = f"{char.cutin}.ehp"
        duel_tab, school, _, _ = characters[cutin_name]
        voice_name = f"{'yubel' if char.guest_id == 137 else char.stem}_voice.bin"
        addr, size = find_iso_entry(args.tf3_iso, f"PSP_GAME/USRDIR/DUEL/{cutin_name}")
        raw = gx.read_iso_slice(args.tf3_iso, addr, size)
        dialogue_raw = raw
        if char.dialogue_archive != char.cutin:
            addr, size = find_iso_entry(args.tf3_iso, f"PSP_GAME/USRDIR/DUEL/{char.dialogue_archive}.ehp")
            dialogue_raw = gx.read_iso_slice(args.tf3_iso, addr, size)
        dialogue = dict(gx.parse_ehp(dialogue_raw))
        actions = voice_actions(char)
        timing = scene_voice_timing(raw, char, triggers)
        lines = voice_subtitle_indices(char.name, dialogue, actions, char.voice_main, char.voice_start)
        if recipe_ids[char.cutin][0] != allocated_ids[char.tf3_recipe]:
            raise ValueError(f"{char.name}: first recipe changed")
        cutin_size, sounds = convert_cutin(template, raw, args.tf3_iso, char,
                                           os.path.join(args.gx_data_dir, cutin_name), dialogue)
        voice_size, clip_count = write_voice(actions, banks, timing,
                                             os.path.join(args.gx_data_dir, voice_name))
        sound_symbol = f"g_gx_sound_{char.stem}"
        sound_rows = "".join(f"    {{{slot}, {frame}, {sound:#x}}},\n" for slot, frame, sound in sounds)
        arrays.append(f"static const gx_cutin_sound {sound_symbol}[] = {{\n{sound_rows}    {{0xffff, 0, 0}},\n}};\n")
        field_rows = ",\n            ".join("{" + ", ".join(hex(v) for v in row) + "}" for row in char.effects)
        entries.append(
            "    {\n"
            f"        {char.guest_id}, {json.dumps(char.name)}, {json.dumps(cutin_name)}, {json.dumps(voice_name)},\n"
            f"        {{{', '.join(map(str, recipe_ids[char.cutin]))}}},\n"
            f"        {sound_symbol}, {DISC_OPEN_FRAME.get(char.scene_suffix, 0)}, {duel_tab}, {school},\n"
            f"        {{{', '.join(map(str, lines))}}},\n"
            f"        {{{', '.join(map(str, char.joints))}}},\n"
            "        {\n"
            f"            {field_rows},\n"
            "        },\n"
            "    },\n"
        )
        print(f"{char.name}: {len(recipe_ids[char.cutin])} recipes, cut-in {cutin_size:,} B, voice {voice_size:,} B ({clip_count} clips)")

    alt_entries = []
    for alt in ALT_COSTUMES:
        cutin_name = f"{alt.archive}.ehp"
        da, ds = find_iso_entry(args.tf1_iso, f"PSP_GAME/USRDIR/DUEL/{alt.tf1_donor.upper()}")
        raw1 = gx.read_iso_slice(args.tf1_iso, da, ds)
        addr, size = find_iso_entry(args.tf3_iso, f"PSP_GAME/USRDIR/DUEL/{cutin_name}")
        raw3 = gx.read_iso_slice(args.tf3_iso, addr, size)
        alt_size = convert_alt_cutin(raw1, raw3, args.tf3_iso, alt, os.path.join(args.gx_data_dir, cutin_name))
        _, _, voice_main, voice_start = characters[cutin_name]
        dialogue = dict(gx.parse_ehp(raw3))
        actions = alt_voice_actions(voice_main, voice_start, dialogue)
        voice_name = f"{alt.stem}_voice.bin"
        write_voice(actions, banks, scene_voice_timing(raw3, alt, triggers),
                    os.path.join(args.gx_data_dir, voice_name))
        lines = voice_subtitle_indices(cutin_name, dialogue, actions, voice_main, voice_start)
        words = ", ".join(str(lines[i] + 1 if i in actions else 0) for i in range(len(lines)))
        line_symbol = f"g_gx_words_{alt.stem}"
        arrays.append(f"static const uint16_t {line_symbol}[] = {{{words}}};\n")
        field_rows = ",\n            ".join("{" + ", ".join(hex(v) for v in row) + "}" for row in alt.effects)
        alt_entries.append(
            "    {\n"
            f"        {alt.char_id}, {alt.costume}, {alt.duel_class}, {json.dumps(cutin_name)}, {json.dumps(voice_name)},\n"
            f"        {{{', '.join(map(str, recipe_ids[alt.archive]))}}},\n"
            f"        {line_symbol}, sizeof {line_symbol} / sizeof *{line_symbol},\n"
            f"        {{{', '.join(map(str, alt.joints))}}},\n"
            "        {\n"
            f"            {field_rows},\n"
            "        },\n"
            "    },\n"
        )
        print(f"Alt char={alt.char_id} costume={alt.costume}: {cutin_name} ({alt_size:,} B)")

    with open(os.path.join(args.gx_data_dir, "gx_characters.h"), "w", encoding="utf-8", newline="\n") as f:
        f.write("/* Generated by tools/build_tf3_chars.py. */\n")
        f.write(f"#define GX_ALT_COMBAT_CUE_BASE {ALT_COMBAT_CUE_BASE}u\n")
        f.writelines(arrays)
        f.write("\nstatic const gx_recipe g_gx_recipes[] = {\n")
        f.writelines(recipe_entries)
        f.write("};\n\nstatic const gx_character g_gx_characters[] = {\n")
        f.writelines(entries)
        f.write("};\n\nstatic const gx_alt_costume g_gx_alt_costumes[] = {\n")
        f.writelines(alt_entries)
        f.write("};\n")


if __name__ == "__main__":
    main()
