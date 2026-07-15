import json
import os
import re

MAP_PATH = os.path.join(os.path.dirname(__file__), "map.json")


class AutoresearchMapper:
    """Converts legacy ASCII-glyph Nepali fonts (Preeti and its relatives —
    Gorkhapatra, NayaNepal, HimalayaBoldGopa, etc.) to Unicode Devanagari.

    Each font is a fully independent rule set loaded from map.json under
    map.json[font_name]["rules"] -- there is NO inheritance between fonts,
    even if one started life as a copy of another. Conversion is a
    three-stage per-token pipeline:
        pre-rules (regex, in order) -> character-map (1:1 substitution)
        -> post-rules (regex, in order)

    Public API (do not change shape -- prepare.py depends on this exactly):
        AutoresearchMapper()                       -- loads map.json
        .available_fonts                           -- list of loaded font names
        .preeti_to_unicode(text, font="Preeti")     -- convert text using that font's rules
    """

    def __init__(self, map_path=MAP_PATH):
        with open(map_path, "r", encoding="utf-8") as f:
            self._raw = json.load(f)

        self._fonts = {}
        for font_name, font_data in self._raw.items():
            rules = font_data.get("rules", {})
            self._fonts[font_name] = {
                "character_map": rules.get("character-map", {}),
                "pre_rules": self._compile_rules(rules.get("pre-rules", [])),
                "post_rules": self._compile_rules(rules.get("post-rules", [])),
            }

        self.available_fonts = list(self._fonts.keys())

    @staticmethod
    def _compile_rules(rule_list):
        """Each entry is expected as a [pattern, replacement] pair. Also
        accepts {"pattern": ..., "replacement": ...} dicts defensively,
        in case map.json entries were hand-written that way."""
        compiled = []
        for entry in rule_list:
            if isinstance(entry, dict):
                pattern, replacement = entry["pattern"], entry.get("replacement", "")
            else:
                pattern, replacement = entry[0], entry[1]
            compiled.append((re.compile(pattern), replacement))
        return compiled

    def _resolve_font(self, font):
        if font in self._fonts:
            return font
            
        # 1. Lowercase and strip non-alphanumeric characters
        normalize = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
        target = normalize(font)
        
        # 2. Strip common font style modifiers so "preetibold" becomes "preeti"
        target = re.sub(r"(bold|italic|regular|medium|oblique)$", "", target)
        
        for name in self._fonts:
            # Also clean the registered font names just in case
            clean_name = re.sub(r"(bold|italic|regular|medium|oblique)$", "", normalize(name))
            if clean_name == target:
                return name
                
        raise KeyError(
            f"Font '{font}' not found in map.json. Available fonts: {self.available_fonts}"
        )

    def preeti_to_unicode(self, text, font="Preeti"):
        font_name = self._resolve_font(font)
        rules = self._fonts[font_name]

        # Split on whitespace but KEEP the whitespace tokens (including
        # newlines) so multi-line samples round-trip exactly -- only the
        # non-whitespace tokens get converted.
        parts = re.split(r"(\s+)", text)
        converted = [
            part if part == "" or part.isspace() else self._convert_token(part, rules)
            for part in parts
        ]
        return "".join(converted)

    @staticmethod
    def _convert_token(token, rules):
        for pattern, replacement in rules["pre_rules"]:
            token = pattern.sub(replacement, token)

        token = "".join(rules["character_map"].get(ch, ch) for ch in token)

        for pattern, replacement in rules["post_rules"]:
            token = pattern.sub(replacement, token)

        return token