# train.py (THE AGENT EDITS THIS FILE)
#
# Preeti -> Unicode conversion, driven entirely by map.json.
# Algorithm mirrors casualsnek/npttf2utf's FontMapper.map_to_unicode:
#   1. Split text into whitespace / non-whitespace tokens (rules are applied per "word")
#   2. Apply pre-rules (regex) to the raw token
#   3. Apply the character-map, one source character -> one (or more) unicode chars
#   4. Apply post-rules (regex) to fix up ordering (matras, conjuncts, etc.)
#
# The agent loop is expected to iterate on map.json (character-map / pre-rules /
# post-rules) to improve conversion quality against a gold eval set. This file
# should stay a thin, correct harness around that data -- put fixes in map.json,
# not as new hardcoded logic here, unless a fix genuinely can't be expressed as
# a regex rule or character mapping.

import json
import os
import re


class MapFileNotFoundException(Exception):
    pass


class NoMapForOriginException(Exception):
    pass


class AutoresearchMapper:
    """
    Loads conversion rules for a given source font (default: Preeti) from
    map.json and converts strings written in that font to Devanagari unicode.
    """

    # Tokenizer used by the reference implementation: split into runs of
    # whitespace or runs of non-whitespace, and apply rules per-token.
    _SPLIT_PATTERN = re.compile(r'(\s+|\S+)')

    def __init__(self, map_json_path=None, from_font="Preeti"):
        if map_json_path is None:
            map_json_path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "map.json")

        try:
            with open(map_json_path, "r", encoding="utf-8") as f:
                self.all_rules = json.load(f)
        except FileNotFoundError as e:
            raise MapFileNotFoundException(str(e))

        self.from_font = from_font
        self.supported_maps = list(self.all_rules.keys())

        if from_font not in self.all_rules:
            raise NoMapForOriginException(
                "No mapping found for font '{}'. Available: {}".format(
                    from_font, self.supported_maps
                )
            )

        rules = self.all_rules[from_font]["rules"]
        self.character_map = rules.get("character-map", {})

        # Pre-compile regex rules once instead of on every call.
        self.pre_rules = [(re.compile(pattern), repl) for pattern, repl in rules.get("pre-rules", [])]
        self.post_rules = [(re.compile(pattern), repl) for pattern, repl in rules.get("post-rules", [])]

    def preeti_to_unicode(self, text):
        """
        Convert `text` (written in self.from_font, default Preeti) to
        Devanagari unicode, applying pre-rules -> character-map -> post-rules
        per token, exactly as map.json defines them.
        """
        mapped_string = ""

        for word in re.findall(self._SPLIT_PATTERN, text):
            # 1. Pre-rules (regex) applied to the raw token
            for pattern, repl in self.pre_rules:
                word = pattern.sub(repl, word)

            # 2. Character-by-character direct map conversion
            mapped_word = "".join(self.character_map.get(char, char) for char in word)

            # 3. Post-rules (regex) applied to the mapped token
            for pattern, repl in self.post_rules:
                mapped_word = pattern.sub(repl, mapped_word)

            mapped_string += mapped_word

        return mapped_string


if __name__ == "__main__":
    mapper = AutoresearchMapper()
    sample = "sfdsf ldx cgf/o"
    print(mapper.preeti_to_unicode(sample))