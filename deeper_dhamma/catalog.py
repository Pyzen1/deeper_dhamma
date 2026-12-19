"""
Monastic Teacher Catalog, Era Determination, and Episode Metadata Parsing.
"""

import html
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

# Bump this signature version whenever catalog auto-discovery logic changes so
# `ensure_voiceprints_ready()` automatically runs an incremental refresh.
CATALOG_DISCOVERY_VERSION = "v2_dynamic_monastic_2026-12-15"

# Era classifications based on temporal vocal drift and recording media transitions
ERA_ANALOG = "1997_2003"        # Cassette recordings, higher pitch, faster cadence
ERA_EARLY_DIGITAL = "2004_2014"  # Early digital compression, intermediate cadence
ERA_HIGH_DEF = "2015_2026"       # Modern boundary microphones, mature timbre

KNOWN_TEACHERS = [
    {
        "slug": "ajahn_brahmali",
        "display_name": "Ajahn Brahmali",
        "patterns": [r"\bbrahmali\b", r"\bbramali\b"],
        "default_role": "monastic_primary",
        "color": "#ea580c",
    },
    {
        "slug": "ajahn_brahm",
        "display_name": "Ajahn Brahm",
        "patterns": [
            r"brahmavamso",
            r"brahamvamso",
            r"brahmavmso",
            r"brahmvamso",
            r"brahjmavamso",
            r"\bajahn\s*brahm\b",
            r"\bajahn\s+brahmi\b",
            r"\bajahn\s+brahn\b",
            r"\bbrahm\b(?!ali)",
            r"\bajahn\s+bram\b",
            r"\bbram\b(?!ali)",
            r"\bajahn\s+brahms\b",
            r"\bbrahms\b",
            r"\bsannagui\b",
            r"\bsantaguy\b",
        ],
        "default_role": "monastic_primary",
        "color": "#f59e0b",
    },
    {
        "slug": "ajahn_hasapanna",
        "display_name": "Ajahn Hasapanna",
        "patterns": [r"(?:ajahn|ayya)\s+hasapanna\b", r"\bhasapanna\b"],
        "default_role": "monastic_primary",
        "color": "#ec4899",
    },
    {
        "slug": "venerable_sunyo",
        "display_name": "Venerable Sunyo",
        "patterns": [r"(?:venerable|ven|ajahn)\s+sunyo\b", r"\bsunyo\b"],
        "default_role": "monastic_primary",
        "color": "#eab308",
    },
    {
        "slug": "bhante_sujato",
        "display_name": "Bhante Sujato",
        "patterns": [r"(?:bhante|ajahn)\s+sujato\b", r"\bsujato\b"],
        "default_role": "monastic_primary",
        "color": "#10b981",
    },
    {
        "slug": "ayya_vayama",
        "display_name": "Ayya Vayama",
        "patterns": [r"(?:ayya|ayye|ajahn|venerable|ven\.?)\s+vayama\b"],
        "default_role": "monastic_primary",
        "color": "#a855f7",
    },
    {
        "slug": "ajahn_khemavaro",
        "display_name": "Ajahn Khemavaro",
        "patterns": [r"(?:ajahn|venerable)\s+khemavaro\b", r"\bkhemavaro\b"],
        "default_role": "monastic_primary",
        "color": "#14b8a6",
    },
    {
        "slug": "ajahn_appicchato",
        "display_name": "Ajahn Appicchato",
        "patterns": [r"(?:ajahn|venerable|ven)\s+appic+h?ato\b", r"\bappic+h?ato\b", r"\bajahn\s+appi\b"],
        "default_role": "monastic_primary",
        "color": "#06b6d4",
    },
    {
        "slug": "ajahn_santutthi",
        "display_name": "Ajahn Santutthi",
        "patterns": [r"(?:ajahn|venerable|ven\.?)\s+santut+h?i\b", r"\bsantut+h?i\b"],
        "default_role": "monastic_primary",
        "color": "#d97706",
    },
    {
        "slug": "ayya_karunika",
        "display_name": "Ayya Karunika",
        "patterns": [r"(?:ayya|ayye)\s+karunika\b", r"\bkarunika\b"],
        "default_role": "monastic_primary",
        "color": "#f43f5e",
    },
    {
        "slug": "ayya_seri",
        "display_name": "Ayya Seri",
        "patterns": [r"(?:ayya|ayye)\s+seri\b", r"\bseri\b"],
        "default_role": "monastic_primary",
        "color": "#8b5cf6",
    },
    {
        "slug": "bhante_gunaratana",
        "display_name": "Bhante Gunaratana",
        "patterns": [r"gunaratana\b", r"\bbhante\s+g\b"],
        "default_role": "monastic_primary",
        "color": "#b45309",
    },
    {
        "slug": "venerable_cittapalo",
        "display_name": "Venerable Cittapalo",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+cittapalo\b", r"\bcittapalo\b"],
        "default_role": "monastic_primary",
        "color": "#0284c7",
    },
    {
        "slug": "venerable_nitho",
        "display_name": "Venerable Nitho",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+nitho\b", r"\bnitho\b"],
        "default_role": "monastic_primary",
        "color": "#059669",
    },
    {
        "slug": "ayya_visuddhi",
        "display_name": "Ayya Visuddhi",
        "patterns": [r"(?:ayya|ayye)\s+visuddhi\b", r"\bvisuddhi\b"],
        "default_role": "monastic_primary",
        "color": "#d946ef",
    },
    {
        "slug": "venerable_jhanarato",
        "display_name": "Venerable Jhanarato",
        "patterns": [
            r"(?:venerable|ven|bhante|ajahn)\s+jhanarato\b",
            r"\bjhanarato\b",
            r"\b(?:venerable|ven|bhante|ajahn)\s+jr\b",
        ],
        "default_role": "monastic_primary",
        "color": "#6366f1",
    },
    {
        "slug": "ajahn_dhiravamso",
        "display_name": "Ajahn Dhiravamso",
        "patterns": [r"(?:ajahn|venerable|ven)\s+dh?iravamso\b", r"\bdh?iravamso\b"],
        "default_role": "monastic_primary",
        "color": "#ca8a04",
    },
    {
        "slug": "venerable_ekaggata",
        "display_name": "Venerable Ekaggata",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+ekag+at+a\b", r"\bekag+at+a\b"],
        "default_role": "monastic_primary",
        "color": "#0d9488",
    },
    {
        "slug": "venerable_munissara",
        "display_name": "Venerable Munissara",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+munissara\b", r"\bmunissara\b"],
        "default_role": "monastic_primary",
        "color": "#4f46e5",
    },
    {
        "slug": "bhante_akaliko",
        "display_name": "Bhante Akaliko",
        "patterns": [r"(?:bhante|venerable|ven|ajahn)\s+akaliko\b", r"\bakaliko\b"],
        "default_role": "monastic_primary",
        "color": "#16a34a",
    },
    {
        "slug": "ajahn_chandako",
        "display_name": "Ajahn Chandako",
        "patterns": [r"(?:ajahn|venerable|ven)\s+chandako\b", r"\bchandako\b"],
        "default_role": "monastic_primary",
        "color": "#c2410c",
    },
    {
        "slug": "ajahn_kassapa",
        "display_name": "Ajahn Kassapa",
        "patterns": [r"(?:ajahn|venerable|ven)\s+kassapa\b", r"\bkassapa\b"],
        "default_role": "monastic_primary",
        "color": "#9333ea",
    },
    {
        "slug": "ajahn_sangharatana",
        "display_name": "Ajahn Sangharatana",
        "patterns": [r"(?:ajahn|venerable|ven)\s+sangharatana\b", r"\bsangharatana\b"],
        "default_role": "monastic_primary",
        "color": "#e11d48",
    },
    {
        "slug": "ajahn_pasada",
        "display_name": "Ajahn Pasada",
        "patterns": [r"(?:ajahn|venerable|ven)\s+pasada\b", r"\bpasada\b"],
        "default_role": "monastic_primary",
        "color": "#2563eb",
    },
    {
        "slug": "venerable_bodhidhaja",
        "display_name": "Venerable Bodhidhaja",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+bodhidhaja\b", r"\bbodhidhaja\b"],
        "default_role": "monastic_primary",
        "color": "#38bdf8",
    },
    {
        "slug": "venerable_buddharakkhita",
        "display_name": "Venerable Buddharakkhita",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+buddharakkhita\b", r"\bbuddharakkhita\b"],
        "default_role": "monastic_primary",
        "color": "#0891b2",
    },
    {
        "slug": "ajahn_cunda",
        "display_name": "Ajahn Cunda",
        "patterns": [r"(?:ajahn|bhante|venerable)\s+cunda\b"],
        "default_role": "monastic_primary",
        "color": "#65a30d",
    },
    {
        "slug": "ajahn_nissarano",
        "display_name": "Ajahn Nissarano",
        "patterns": [r"(?:ajahn|venerable)\s+nissarano\b", r"\bnissarano\b"],
        "default_role": "monastic_primary",
        "color": "#7c3aed",
    },
    {
        "slug": "ajahn_dhammasiha",
        "display_name": "Ajahn Dhammasiha",
        "patterns": [r"(?:ajahn|venerable)\s+dhammasiha\b", r"\bdhammasiha\b"],
        "default_role": "monastic_primary",
        "color": "#b91c1c",
    },
    {
        "slug": "ajahn_mudito",
        "display_name": "Ajahn Mudito",
        "patterns": [r"(?:ajahn|venerable|ven)\s+mudito\b", r"\bmudito\b"],
        "default_role": "monastic_primary",
        "color": "#84cc16",
    },
    {
        "slug": "ajahn_mudu",
        "display_name": "Ajahn Mudu",
        "patterns": [r"(?:ajahn|venerable|ven\.?|bhikkhu|bhante)\s+mudu\b"],
        "default_role": "monastic_primary",
        "color": "#10b981",
    },
    {
        "slug": "venerable_radha",
        "display_name": "Venerable Radha",
        "patterns": [r"(?:venerable|ven\.?|bhante|ajahn)\s+radha\b"],
        "default_role": "monastic_primary",
        "color": "#0284c7",
    },
    {
        "slug": "venerable_nibbuto",
        "display_name": "Venerable Nibbuto",
        "patterns": [r"(?:venerable|ven|bhante|ajahn)\s+nibbuto\b", r"\bnibbuto\b"],
        "default_role": "monastic_primary",
        "color": "#0d9488",
    },
    {
        "slug": "venerable_ananda",
        "display_name": "Venerable Ananda",
        "patterns": [r"(?:venerable|ven|bhante)\s+ananda\b"],
        "default_role": "monastic_primary",
        "color": "#64748b",
    },
    {
        "slug": "venerable_upasama",
        "display_name": "Venerable Upasama",
        "patterns": [r"(?:venerable|ven\.?|ajahn|bhante)\s+upasama\b"],
        "default_role": "monastic_primary",
        "color": "#d97706",
    },
    {
        "slug": "venerable_jhayako",
        "display_name": "Venerable Jhayako",
        "patterns": [r"(?:venerable|ven\.?|bhante|ajahn)\s+jhayako\b"],
        "default_role": "monastic_primary",
        "color": "#9333ea",
    },
    {
        "slug": "ajahn_chah",
        "display_name": "Ajahn Chah",
        "patterns": [r"ajahn\s+chah\b", r"acha?n\s+chah?\b"],
        "default_role": "monastic_primary",
        "color": "#78350f",
    },
    {
        "slug": "ajahn_nyanadhammo",
        "display_name": "Ajahn Nyanadhammo",
        "patterns": [r"(?:ajahn|venerable|ven\.?|bhante)\s+nyanadhammo\b", r"\bnyanadhammo\b"],
        "default_role": "monastic_primary",
        "color": "#f97316",
    },
    {
        "slug": "ajahn_sampasadana",
        "display_name": "Ajahn Sampasadana",
        "patterns": [
            r"(?:ajahn|venerable|ven\.?|bhante)\s+sampasadana\b",
            r"\bsampasadana\b",
            r"(?:venerable|ven\.?|ajahn|bhante)\s+sampa\b",
        ],
        "default_role": "monastic_primary",
        "color": "#22c55e",
    },
    {
        "slug": "ajahn_jenti",
        "display_name": "Ajahn Jenti",
        "patterns": [r"(?:ajahn|venerable|ven\.?|bhante)\s+jenti\b"],
        "default_role": "monastic_primary",
        "color": "#06b6d4",
    },
    {
        "slug": "venerable_mettaji",
        "display_name": "Venerable Mettaji",
        "patterns": [r"(?:venerable|ven\.?|bhante|bhikkhu|ajahn)\s+mettaji\b", r"\bmettaji\b"],
        "default_role": "monastic_primary",
        "color": "#8b5cf6",
    },
    {
        "slug": "venerable_patipada",
        "display_name": "Venerable Patipada",
        "patterns": [r"(?:venerable|ven\.?|ayya|ajahn)\s+patipada\b"],
        "default_role": "monastic_primary",
        "color": "#ec4899",
    },
    {
        "slug": "venerable_hue_can",
        "display_name": "Venerable Hue Can",
        "patterns": [r"(?:venerable|ven\.?|ajahn|bhante)\s+hue\s+can\b"],
        "default_role": "monastic_primary",
        "color": "#14b8a6",
    },
    {
        "slug": "venerable_amaranatho",
        "display_name": "Venerable Amaranatho",
        "patterns": [r"(?:venerable|ven\.?|ajahn|bhante)\s+amaranatho\b", r"\bamaranatho\b"],
        "default_role": "monastic_primary",
        "color": "#3b82f6",
    },
    {
        "slug": "bhante_jag",
        "display_name": "Bhante Jag",
        "patterns": [r"\bbhante\s+jag\b"],
        "default_role": "monastic_primary",
        "color": "#a855f7",
    },
    {
        "slug": "ajahn_canda",
        "display_name": "Ajahn Canda",
        "patterns": [r"(?:ajahn|ayya|bhikkhuni|venerables?|ven\.?)\s+canda\b"],
        "default_role": "monastic_primary",
        "color": "#f43f5e",
    },
    {
        "slug": "ajahn_sucitto",
        "display_name": "Ajahn Sucitto",
        "patterns": [r"(?:ajahn|venerable|ven\.?)\s+sucitto\b", r"\bsucitto\b"],
        "default_role": "monastic_primary",
        "color": "#d97706",
    },
    {
        "slug": "ajahn_plien",
        "display_name": "Ajahn Plien",
        "patterns": [r"(?:ajahn|luang\s+por)\s+plien\b"],
        "default_role": "monastic_primary",
        "color": "#b45309",
    },
    {
        "slug": "ajahn_dtun",
        "display_name": "Ajahn Dtun",
        "patterns": [r"(?:ajahn|luang\s+por)\s+dtun\b"],
        "default_role": "monastic_primary",
        "color": "#047857",
    },
    {
        "slug": "venerable_upekkha",
        "display_name": "Venerable Upekkha",
        "patterns": [r"(?:venerables?|ven\.?|ayya|ajahn)\s+(?:canda\s+and\s+)?upekkha\b"],
        "default_role": "monastic_primary",
        "color": "#0ea5e9",
    },
    {
        "slug": "venerable_nivato",
        "display_name": "Venerable Nivato",
        "patterns": [r"(?:venerable|ven\.?|bhante|ajahn)\s+nivato\b", r"\bnivato\b"],
        "default_role": "monastic_primary",
        "color": "#7c3aed",
    },
    {
        "slug": "venerable_sumangalo",
        "display_name": "Venerable Sumangalo",
        "patterns": [r"(?:venerable|ven\.?|bhante|ajahn)\s+sumangalo\b", r"\bsumangalo\b"],
        "default_role": "monastic_primary",
        "color": "#65a30d",
    },
    {
        "slug": "ajahn_pasanno",
        "display_name": "Ajahn Pasanno",
        "patterns": [r"(?:ajahn|venerable|ven\.?)\s+pasanno\b", r"\bpasanno\b"],
        "default_role": "monastic_primary",
        "color": "#c2410c",
    },
    {
        "slug": "ayya_santussika",
        "display_name": "Ayya Santussika",
        "patterns": [r"(?:ayya|venerable|ven\.?|ajahn)\s+santussika\b", r"\bsantussika\b"],
        "default_role": "monastic_primary",
        "color": "#db2777",
    },
    {
        "slug": "ayya_tathaaloka",
        "display_name": "Ayya Tathaaloka",
        "patterns": [r"(?:ayya|bhikkhuni\s+ayya|venerable|ven\.?)\s+tatha+loka\b", r"\btatha+loka\b"],
        "default_role": "monastic_primary",
        "color": "#e11d48",
    },
    {
        "slug": "venerable_nirodha",
        "display_name": "Venerable Nirodha",
        "patterns": [r"(?:venerable|ven\.?|ayya|ajahn)\s+nirodha\b"],
        "default_role": "monastic_primary",
        "color": "#2563eb",
    },
    {
        "slug": "venerable_mettavihari",
        "display_name": "Venerable Mettavihari",
        "patterns": [r"(?:venerable|ven\.?|bhante|ajahn)\s+mettavihari\b", r"\bmettavihari\b"],
        "default_role": "monastic_primary",
        "color": "#16a34a",
    },
    {
        "slug": "venerable_acala",
        "display_name": "Venerable Acala",
        "patterns": [r"(?:venerable|ven\.?|bhante|ajahn)\s+ach?ala\b"],
        "default_role": "monastic_primary",
        "color": "#4f46e5",
    },
    {
        "slug": "bhante_saddhavihari",
        "display_name": "Bhante Saddhavihari",
        "patterns": [r"(?:bhante|venerable|ven\.?|ajahn)\s+saddhavihari\b", r"\bsaddhavihari\b"],
        "default_role": "monastic_primary",
        "color": "#0891b2",
    },
    {
        "slug": "venerable_gotami",
        "display_name": "Venerable Gotami",
        "patterns": [r"(?:venerable|ven\.?|ayya|bhikkhuni)\s+gotami\b"],
        "default_role": "monastic_primary",
        "color": "#c026d3",
    },
    {
        "slug": "venerable_vimutto",
        "display_name": "Venerable Vimutto",
        "patterns": [r"(?:venerable|ven\.?|bhante|ajahn)\s+vimutto\b", r"\bvimutto\b"],
        "default_role": "monastic_primary",
        "color": "#059669",
    },
    {
        "slug": "bhikkhuni_kusuma",
        "display_name": "Bhikkhuni Kusuma",
        "patterns": [r"(?:bhikkhuni|ayya|venerable|ven\.?)\s+kusuma\b"],
        "default_role": "monastic_primary",
        "color": "#be185d",
    },
    {
        "slug": "ajahn_susara",
        "display_name": "Ajahn Sidhar Susara",
        "patterns": [r"(?:ajahn\s+sidhar|venerable|ven\.?|ajahn)\s+susara\b"],
        "default_role": "monastic_primary",
        "color": "#b91c1c",
    },
    {
        "slug": "venerable_thubten_chokyi",
        "display_name": "Venerable Thubten Chokyi",
        "patterns": [r"(?:venerable|ven\.?)\s+(?:thubten\s+)?chokyi\b"],
        "default_role": "monastic_primary",
        "color": "#7e22ce",
    },
    {
        "slug": "venerable_kelsang_nampur",
        "display_name": "Venerable Kelsang Nampur",
        "patterns": [r"(?:venerable|ven\.?)?\s*kelsang\s+nampur\b"],
        "default_role": "monastic_primary",
        "color": "#0369a1",
    },
    {
        "slug": "gen_kelsang_ani",
        "display_name": "Gen Kelsang Ani",
        "patterns": [r"(?:gen\s+)?kelsang\s+ani\b"],
        "default_role": "monastic_primary",
        "color": "#4338ca",
    },
    {
        "slug": "ajahn_dhammavihari",
        "display_name": "Ajahn Dhammavihari",
        "patterns": [r"(?:professor|prof\.?|venerable|ven\.?|ajahn)\s+(?:ven\.?\s+)?dhammavihari\b"],
        "default_role": "monastic_primary",
        "color": "#a16207",
    },
    {
        "slug": "ajahn_kovilo",
        "display_name": "Ajahn Kovilo",
        "patterns": [r"(?:ajahn|venerable|ven\.?|bhante)\s+kovilo\b", r"\bkovilo\b"],
        "default_role": "monastic_primary",
        "color": "#15803d",
    },
    {
        "slug": "venerable_chi_kwang",
        "display_name": "Venerable Chi Kwang Sunim",
        "patterns": [r"(?:venerable|ven\.?)\s+chi\s+kwan[g]?\s+sunim\b"],
        "default_role": "monastic_primary",
        "color": "#6d28d9",
    },
    {
        "slug": "ajahn_jagaro",
        "display_name": "Ajahn Jagaro",
        "patterns": [r"(?:ajahn|venerable|ven\.?)\s+jagaro\b", r"\bjagaro\b"],
        "default_role": "monastic_primary",
        "color": "#f97316",
    },
    {
        "slug": "venerable_pasado",
        "display_name": "Venerable Pasado",
        "patterns": [r"(?:venerable|ven\.?|bhante)\s+pasado\b"],
        "default_role": "monastic_primary",
        "color": "#0ea5e9",
    },
    {
        "slug": "bhante_aranavihari",
        "display_name": "Bhante Aranavihari",
        "patterns": [r"(?:bhante|venerable|ven\.?)\s+arr?anavihar[ia]\b"],
        "default_role": "monastic_primary",
        "color": "#14b8a6",
    },
    {
        "slug": "dennis_sheppard",
        "display_name": "Dennis Sheppard",
        "patterns": [r"\bdenn?is\s+sheppard\b"],
        "default_role": "lay_teacher",
        "color": "#64748b",
    },
    {
        "slug": "steven_towler",
        "display_name": "Steven Towler",
        "patterns": [r"\bste[vp]h?en\s+towler\b"],
        "default_role": "lay_teacher",
        "color": "#475569",
    },
    {
        "slug": "sandra_henville",
        "display_name": "Sandra Henville",
        "patterns": [r"\bsandra\s+henville\b"],
        "default_role": "lay_teacher",
        "color": "#78716c",
    },
    {
        "slug": "drew_bellamy",
        "display_name": "Drew Bellamy",
        "patterns": [r"\bdrew\s+bellamy\b"],
        "default_role": "lay_teacher",
        "color": "#52525b",
    },
    {
        "slug": "kathryn_choules",
        "display_name": "Kathryn Choules",
        "patterns": [r"\bkathryn\s+choules\b"],
        "default_role": "lay_teacher",
        "color": "#71717a",
    },
    {
        "slug": "upasika_viveka",
        "display_name": "Upasika Viveka",
        "patterns": [
            r"\bupasika\s+viveka\b",
            r"(?:^|\|\s*)viveka(?:\s*\||$)",
            r"\bviveka\s+the\s+(?:boundless|armadale)\s+meditation\s+group\b",
        ],
        "default_role": "lay_teacher",
        "color": "#6b7280",
    },
    {
        "slug": "brigid_lowry",
        "display_name": "Brigid Lowry",
        "patterns": [r"\bbrigid\s+lowry\b"],
        "default_role": "lay_teacher",
        "color": "#57534e",
    },
    {
        "slug": "ananda_thilakasiri",
        "display_name": "Ananda Thilakasiri",
        "patterns": [r"\bananda\s+thilakasiri\b"],
        "default_role": "lay_teacher",
        "color": "#94a3b8",
    },
    {
        "slug": "cecilia_mitra",
        "display_name": "Cecilia Mitra",
        "patterns": [r"\bcecilia\s+mitra\b"],
        "default_role": "lay_teacher",
        "color": "#64748b",
    },
    {
        "slug": "dr_brian_walker",
        "display_name": "Dr Brian Walker",
        "patterns": [r"\b(?:dr\.?\s+)?brian\s+walker\b"],
        "default_role": "lay_teacher",
        "color": "#475569",
    },
    {
        "slug": "geetha_mendis",
        "display_name": "Geetha Mendis",
        "patterns": [r"\bgeetha\s+mendis\b"],
        "default_role": "lay_teacher",
        "color": "#78716c",
    },
    {
        "slug": "mahinda_wijeratne",
        "display_name": "Mahinda Wijeratne",
        "patterns": [r"\bmahinda\s+wijeratne\b"],
        "default_role": "lay_teacher",
        "color": "#52525b",
    },
    {
        "slug": "chris_perrier",
        "display_name": "Chris Perrier",
        "patterns": [r"\bchris\s+perrier\b"],
        "default_role": "lay_teacher",
        "color": "#71717a",
    },
    {
        "slug": "len_warren",
        "display_name": "Len Warren",
        "patterns": [r"\blen\s+warren\b"],
        "default_role": "lay_teacher",
        "color": "#6b7280",
    },
    {
        "slug": "sue_lee",
        "display_name": "Sue Lee",
        "patterns": [r"\bsue\s+lee\b"],
        "default_role": "lay_teacher",
        "color": "#57534e",
    },
    {
        "slug": "richard_yin",
        "display_name": "Dr Richard Yin",
        "patterns": [r"\b(?:dr\.?\s+)?richard\s+yin\b"],
        "default_role": "lay_teacher",
        "color": "#94a3b8",
    },
    {
        "slug": "sol_hanna",
        "display_name": "Sol Hanna",
        "patterns": [r"\bsol\s+hanna\b"],
        "default_role": "lay_teacher",
        "color": "#64748b",
    },
    {
        "slug": "richard_thomas",
        "display_name": "Richard Thomas",
        "patterns": [r"\brichard\s+thomas\b"],
        "default_role": "lay_teacher",
        "color": "#475569",
    },
    {
        "slug": "sky_dawson",
        "display_name": "Sky Dawson",
        "patterns": [r"\bsky\s+dawson\b"],
        "default_role": "lay_teacher",
        "color": "#78716c",
    },
    {
        "slug": "john_waite",
        "display_name": "John Waite",
        "patterns": [r"\bjohn\s+waite\b"],
        "default_role": "lay_teacher",
        "color": "#52525b",
    },
    {
        "slug": "matt_gibson",
        "display_name": "Matt Gibson",
        "patterns": [r"\bmatt\s+gibson\b"],
        "default_role": "lay_teacher",
        "color": "#71717a",
    },
    {
        "slug": "christiane_purcell",
        "display_name": "Christiane Purcell",
        "patterns": [r"\bchristiane\s+purcell\b"],
        "default_role": "lay_teacher",
        "color": "#6b7280",
    },
    {
        "slug": "behram_ghista",
        "display_name": "Behram Ghista",
        "patterns": [r"\bbehram\s+ghista\b"],
        "default_role": "lay_teacher",
        "color": "#57534e",
    },
    {
        "slug": "jacob_meddin",
        "display_name": "Jacob Meddin",
        "patterns": [r"\bjacob\s+meddin\b"],
        "default_role": "lay_teacher",
        "color": "#94a3b8",
    },
    {
        "slug": "kathryn_yew",
        "display_name": "Kathryn Yew",
        "patterns": [r"\bkathryn\s+yew\b"],
        "default_role": "lay_teacher",
        "color": "#64748b",
    },
]


def determine_era(year: int) -> str:
    """Returns the acoustic era tag based on the recording year."""
    if year <= 2003:
        return ERA_ANALOG
    elif 2004 <= year <= 2014:
        return ERA_EARLY_DIGITAL
    else:
        return ERA_HIGH_DEF


def extract_recording_year(text: str, fallback_year: int = 2010) -> int:
    """
    Extracts the true recording year from an episode title or filename for
    acoustic era determination, handling backfilled talks whose upload date
    prefix differs from the trailing recording date (e.g. `_14_12_2003.mp3`).
    """
    # 1. Trailing numeric date DD_MM_YYYY or DD-MM-YYYY (e.g. _14_12_2003, _28_03_2004)
    m_num = re.search(r"(?:^|[_\-\s])(0?[1-9]|[12]\d|3[01])[_\-](0?[1-9]|1[0-2])[_\-](19\d\d|20\d\d)(?:$|[_\-\s\.])", text)
    if m_num:
        return int(m_num.group(3))

    # 2. Spelled-out month + year (e.g. 15_august_2001, november_2011, 10_nov_2024)
    for m_word in re.finditer(r"(?:^|[_\-\s])([A-Za-z]+)[_\-\s]+(19\d\d|20\d\d)(?:$|[_\-\s\.])", text):
        if m_word.group(1).lower() in MONTH_MAP:
            return int(m_word.group(2))

    # 3. Retreat / series year inside filename after leading YYYY-MM-DD_ upload prefix
    stripped = re.sub(r"^(19\d\d|20\d\d)[_\-]\d{2}[_\-]\d{2}[_\-]+", "", text)
    m_inner_yr = re.search(r"(?:^|[_\-\s])(199\d|20[012]\d)(?:$|[_\-\s\.])", stripped)
    if m_inner_yr:
        return int(m_inner_yr.group(1))

    # 4. Leading year prefix
    m_lead = re.match(r"^(199\d|20[012]\d)(?:$|[_\-\s\.])", text)
    if m_lead:
        return int(m_lead.group(1))

    return fallback_year


_MONTH_WORDS = frozenset({
    "january", "jan", "february", "feb", "march", "mar", "april", "apr",
    "may", "june", "jun", "july", "jul", "august", "aug",
    "september", "sep", "sept", "october", "oct", "november", "nov", "december", "dec",
})

_DYNAMIC_HONORIFICS: List[Tuple[re.Pattern, str, str]] = [
    (re.compile(r"^rev(?:\s*\.\s*|\s+)sr\.?$", re.IGNORECASE), "rev_sr", "Rev. Sr."),
    (re.compile(r"^(?:venerables?|ven\.?)$", re.IGNORECASE), "venerable", "Venerable"),
    (re.compile(r"^bhikkhunis?$", re.IGNORECASE), "bhikkhuni", "Bhikkhuni"),
    (re.compile(r"^bhikkhus?$", re.IGNORECASE), "bhikkhu", "Bhikkhu"),
    (re.compile(r"^bhante$", re.IGNORECASE), "bhante", "Bhante"),
    (re.compile(r"^sayalay$", re.IGNORECASE), "sayalay", "Sayalay"),
    (re.compile(r"^ajahn$", re.IGNORECASE), "ajahn", "Ajahn"),
    (re.compile(r"^ayya$", re.IGNORECASE), "ayya", "Ayya"),
]

_DYNAMIC_MONASTIC_STOPWORDS = _MONTH_WORDS | frozenset({
    "day", "days", "ordination", "sangha", "monastery", "monasteries", "monk", "monks",
    "nun", "nuns", "patimokkha", "precepts", "vinaya", "vows", "retreat", "retreats",
    "group", "groups", "talk", "talks", "chanting", "meditation", "society", "foundation",
    "council", "ceremony", "community", "history", "lineage", "tradition", "refuge",
    "and", "or", "with", "of", "the", "in", "on", "at", "to", "for", "from", "by",
    "is", "are", "was", "were", "be", "an", "a", "as", "into", "about", "our", "your",
    "message", "story", "stories", "life", "teachings", "teaching", "dhamma", "dharma",
    "sutta", "suttas", "buddha", "buddhism", "buddhist", "blessing", "blessings",
    "speaking", "discussing", "explaining", "talking", "leading", "teaching",
    "session", "sessions", "weekend", "friday", "monday", "tuesday", "wednesday",
    "thursday", "saturday", "sunday", "panel", "discussion", "qa", "question", "questions",
    "guided", "night", "morning", "evening", "afternoon", "interview", "guest", "speaker",
    "visiting", "senior", "junior", "elder", "forest", "city", "center", "centre",
    "working", "finding", "living", "knowing", "being", "restoring", "cultivating",
    "celebration", "anniversary", "pilgrimage", "opening", "closing", "memorial",
    "book", "club", "dhammaloka", "bodhinyana", "dhammasara", "armadale", "jhana",
    "grove", "perth", "australia", "western", "international", "national", "world",
})

_TWO_WORD_MONASTIC_FIRST_NAMES = frozenset({
    "robina", "thubten", "fa", "tenzin", "pema", "lobsang", "hsing",
    "sheng", "yin", "chuan", "cheng", "xing", "shi", "chi", "master",
})

_HISTORICAL_MONASTIC_SLUGS = frozenset({
    "ajahn_chah",
    "venerable_chah",
    "ajahn_mun",
    "venerable_mun",
    "venerable_sariputta",
    "bhikkhu_sariputta",
    "venerable_ananda",
    "bhikkhu_ananda",
    "venerable_moggallana",
    "venerable_mahakassapa",
    "venerable_anuruddha",
    "venerable_rahula",
    "venerable_upali",
    "venerable_punnaji",
    "venerable_angulimala",
    "venerable_nagasena",
    "venerable_buddhaghosa",
    "venerable_bodhidharma",
})


def _strip_possessive_and_normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    ascii_folded = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    cleaned = re.sub(r"(?:['\u2019]s|_s)(?=\b|[|:\s_\-])", "", ascii_folded, flags=re.IGNORECASE)
    return cleaned.lower().replace("_", " ")


def extract_dynamic_monastic_teachers(text: str) -> List[Tuple[str, str]]:
    """
    Extracts unrecognized monastic teachers from episode titles or filenames
    using explicit honorific prefixes (`Ajahn`, `Ayya`, `Bhante`, `Bhikkhu`,
    `Bhikkhuni`, `Venerable`/`Ven.`, `Sayalay`, `Rev. Sr.`) guarded by
    delimiter boundaries and topic/historical-figure stoplists.
    """
    if not text:
        return []

    norm = _strip_possessive_and_normalize(text)
    chunks = re.split(r"[|:\(\)\[\],;\"\u201c\u201d]|\s+-\s+", norm)

    results: List[Tuple[str, str]] = []
    seen_slugs = set()

    hon_union = re.compile(
        r"\b(?:"
        r"rev(?:\s*\.\s*|\s+)sr\.?"
        r"|venerables?"
        r"|ven\.?"
        r"|bhikkhunis?"
        r"|bhikkhus?"
        r"|bhante"
        r"|sayalay"
        r"|ajahn"
        r"|ayya"
        r")(?=\s)",
        re.IGNORECASE,
    )

    for raw_chunk in chunks:
        chunk = " ".join(raw_chunk.strip().split())
        if not chunk:
            continue
        chunk_words = chunk.split()

        for m in hon_union.finditer(chunk):
            raw_hon = m.group(0)
            hon_slug = None
            hon_disp = None
            for pat, slug_p, disp_p in _DYNAMIC_HONORIFICS:
                if pat.fullmatch(raw_hon) or pat.search(raw_hon):
                    hon_slug = slug_p
                    hon_disp = disp_p
                    break
            if not hon_slug or not hon_disp:
                continue

            tail = chunk[m.end():].strip()
            if not tail:
                continue
            tail_words = [w.strip(".") for w in tail.split() if w.strip(".")]
            if not tail_words:
                continue

            w1 = tail_words[0]
            if not re.fullmatch(r"[a-z]{2,24}", w1) or w1 in _DYNAMIC_MONASTIC_STOPWORDS:
                continue

            chosen = [w1]
            if len(tail_words) >= 2:
                w2 = tail_words[1]
                w2_ok = re.fullmatch(r"[a-z]{2,24}", w2) and w2 not in _DYNAMIC_MONASTIC_STOPWORDS
                if w2_ok:
                    # Only include a 2nd name token when `w1` is a known two-word first name
                    # OR when the entire delimiter-isolated chunk is strictly `<honorific> <w1> <w2>`.
                    sole_chunk_match = len(chunk_words) <= len(raw_hon.split()) + 2 and m.start() == 0
                    if w1 in _TWO_WORD_MONASTIC_FIRST_NAMES or sole_chunk_match:
                        chosen.append(w2)

            cand_slug = f"{hon_slug}_{'_'.join(chosen)}"
            if cand_slug in _HISTORICAL_MONASTIC_SLUGS or cand_slug in seen_slugs:
                continue

            disp_words = [
                ("JR" if w == "jr" else w.capitalize())
                for w in chosen
            ]
            cand_display = f"{hon_disp} {' '.join(disp_words)}"
            seen_slugs.add(cand_slug)
            results.append((cand_slug, cand_display))

    return results


_SUGGEST_ORG_REJECT = re.compile(
    r"\b(?:armadale|boundless|meditation\s+group|book\s+club|sakyadhita|ehipassiko|"
    r"wat\b|cambodian|buddhist\s+society|bswa|dhammaloka|bodhinyana|dhammasara|"
    r"friday\s+night|monday\s+night|guided\s+meditation|anniversary|pilgrimage|"
    r"retreat|workshop|festival|ceremony|edition|foundation|international)\b",
    re.IGNORECASE,
)
_SUGGEST_DATE_REJECT = re.compile(
    r"\b(?:19\d\d|20\d\d|january|february|march|april|may|june|july|august|"
    r"september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b"
    r"|\d",
    re.IGNORECASE,
)
_SUGGEST_TOPIC_WORDS = frozenset({
    "meditation", "mindfulness", "buddhism", "dhamma", "dharma", "ordination",
    "illness", "stages", "working", "peace", "happiness", "greed", "activism",
    "seeds", "heart", "life", "love", "practice", "truths", "dying", "living",
    "knowing", "finding", "being", "making", "decision", "courageous", "mental",
    "spiritual", "conversation", "listening", "presence", "message", "opening",
    "generosity", "wisdom", "meaning", "fear", "missing", "prisoner", "mind",
    "fortune", "restoring", "sangha", "pilgrims", "understanding", "foundation",
    "paramitas", "breath", "own", "correct", "the", "and", "for", "with", "from",
    "into", "about", "your", "our", "this", "that", "how", "what", "why", "when",
    "problem", "solved", "opportunity", "discover", "daily", "good", "all",
    "beings", "better", "person", "noble", "eight", "times", "poland", "perth",
    "relief", "compassion", "sutta", "mahaparinibbana", "community", "night",
    "europe", "eastern", "translation", "robots", "artificial", "intelligence",
    "interview", "part",
})
_SUGGEST_NAME_PREFIXES = frozenset({"dr", "prof", "imam", "rev", "sr", "mr", "ms", "mrs", "de", "van", "von", "bin"})


def suggest_speaker_from_title(title: str) -> Optional[str]:
    """
    Tier 2 non-destructive speaker suggestion for `unknown_N` triage:
    returns a resolved monastic or structured pipe-title / guest-speaker
    lay-teacher candidate, or `None` when no trustworthy person name exists.
    """
    if not title:
        return None
    raw = " ".join(html.unescape(str(title)).split()).strip()
    if not raw:
        return None

    primary_slug, primary_disp = identify_primary_teacher(raw)
    if primary_slug != "unknown_teacher":
        return primary_disp

    m_explicit = re.search(
        r"\b(?:[Gg]uest\s+[Ss]peaker|[Ii]nterview\s+[Ww]ith):?\s+"
        r"([A-Z][A-Za-z.\'\-]+(?:\s+[A-Z][A-Za-z.\'\-]+){1,3})",
        raw,
    )
    if m_explicit:
        cand = m_explicit.group(1).strip(" .|:-")
        if cand and not _SUGGEST_ORG_REJECT.search(cand) and not _SUGGEST_DATE_REJECT.search(cand):
            return cand

    if "|" not in raw:
        return None

    for slot in [s.strip() for s in raw.split("|")]:
        if not slot or len(slot) < 4:
            continue
        if any(ch in slot for ch in ("?", ":", '"', "\u201c", "\u201d")):
            continue
        if _SUGGEST_ORG_REJECT.search(slot) or _SUGGEST_DATE_REJECT.search(slot):
            continue
        words = slot.split()
        if not (2 <= len(words) <= 4):
            continue
        valid = True
        for w in words:
            bare = w.strip(".,'\"-")
            if not bare:
                valid = False
                break
            low = bare.lower()
            if low in _SUGGEST_TOPIC_WORDS:
                valid = False
                break
            if not (bare[0].isupper() or low in _SUGGEST_NAME_PREFIXES):
                valid = False
                break
        if valid:
            return slot

    return None


_SELF_ID_TITLE_NORMALIZATION = {
    "venerabem": "Venerable",
    "venerabl": "Venerable",
    "venable": "Venerable",
    "venerable": "Venerable",
    "ajahn": "Ajahn",
    "acharn": "Ajahn",
    "bhante": "Bhante",
    "bhantey": "Bhante",
    "ayya": "Ayya",
    "sayadaw": "Sayadaw",
    "sister": "Sister",
    "brother": "Brother",
    "anagarika": "Anagarika",
    "samaneri": "Samaneri",
    "samanera": "Samanera",
}

_SELF_ID_STOP_WORDS = frozenset({
    "a", "an", "the", "and", "or", "but", "so", "because", "if", "when", "where",
    "from", "here", "there", "today", "yesterday", "tomorrow", "now", "then",
    "very", "just", "really", "actually", "also", "too", "not", "only", "still",
    "i", "me", "my", "i'm", "i'd", "i've", "i'll", "you", "your", "you're",
    "we", "our", "we're", "he", "she", "they", "it", "it's", "that's", "there's",
    "this", "that", "these", "those", "who", "which", "what", "one", "two",
    "at", "in", "on", "of", "for", "to", "with", "as", "by", "about",
    "going", "being", "doing", "having", "called", "name", "names", "person",
    "someone", "somebody", "everyone", "everybody", "anyone", "nobody",
    "introvert", "extrovert", "student", "teacher", "monk", "nun", "bhikkhu",
    "bhikkhuni", "novice", "lay", "buddhist", "meditator", "speaker", "guest",
    "sorry", "glad", "happy", "fine", "good", "well", "ready", "new", "back",
    "sure", "certain", "afraid", "grateful", "thankful", "curious", "wondering",
    "asking", "calling", "speaking", "talking", "listening", "looking", "trying",
    "thinking", "sitting", "standing", "hoping", "wishing", "blessed", "honored",
    "honoured", "excited", "nervous", "originally", "currently", "living",
})

_SELF_ID_NAME_PARTICLES = frozenset({"de", "del", "van", "von", "da", "di", "la", "le", "al", "el", "bin", "binti"})
_SELF_ID_HONORIFICS = frozenset({"dr", "prof", "mr", "mrs", "ms", "miss"})

_SELF_ID_QUOTED_PREFIX = re.compile(
    r"\b(?:he|she|they|someone|somebody|guy|man|woman|lady|person|friend|voice|"
    r"said|says|say|asked|asks|told|tells|replied|called|named|wrote|written|"
    r"if\s+your|whose)[,:\s\"'\u201c]*$",
    re.IGNORECASE,
)

_SELF_ID_MONASTIC_RE = re.compile(
    r"(?:^|[\s,.;:!?\"'\u201c])"
    r"(?:my\s+(?:full\s+)?name(?:'s|\s+is)|i\s+am|i'm)\s+"
    r"(venerable|venerabem|venerabl|venable|ajahn|acharn|bhante|bhantey|ayya|sayadaw|"
    r"sister|brother|anagarika|samaneri|samanera)\s+"
    r"([A-Za-z\u00C0-\u024F'\-]+(?:\s+[A-Za-z\u00C0-\u024F'\-]+)?)",
    re.IGNORECASE,
)

_SELF_ID_LAY_RE = re.compile(
    r"(?:^|[\s,.;:!?\"'\u201c])"
    r"my\s+(?:full\s+)?name(?:'s|\s+is)\s+"
    r"((?:(?:dr|prof|mr|mrs|ms)\.\s+)?[A-Za-z\u00C0-\u024F'\-]+(?:\s+[A-Za-z\u00C0-\u024F'\-]+){0,2})",
    re.IGNORECASE,
)

_SELF_ID_GREETING_IAM_RE = re.compile(
    r"(?:^|[\s,.;:!?\"'\u201c])"
    r"(?:hello+|hellow|hi|hey|good\s+(?:morning|afternoon|evening))[,.\s!]+"
    r"(?:i\s+am|i'm|this\s+is)\s+"
    r"((?:(?:dr|prof|mr|mrs|ms)\.\s+)?[A-Za-z\u00C0-\u024F'\-]+(?:\s+[A-Za-z\u00C0-\u024F'\-]+){1,2})",
    re.IGNORECASE,
)


def _clean_lay_name_tokens(raw_span: str, require_capitalized: bool = False) -> List[str]:
    """Extracts up to 3 valid lay/honorific name tokens from a captured candidate span."""
    tokens = raw_span.strip(" .,!?;:\"'").split()
    kept: List[str] = []
    for idx, tok in enumerate(tokens):
        bare = tok.strip(",!?;:\"'")
        bare_no_dot = bare.rstrip(".")
        if not bare_no_dot:
            break
        low = bare_no_dot.lower()
        if low.endswith(("'s", "'d", "'ve", "'ll", "'re", "'m", "\u2019s")):
            break
        if len(bare_no_dot) < 2 and low not in _SELF_ID_NAME_PARTICLES:
            break
        if low in _SELF_ID_HONORIFICS and idx == 0:
            kept.append(bare_no_dot.title() + ".")
            continue
        if low in _SELF_ID_NAME_PARTICLES and 0 < idx < len(tokens) - 1:
            kept.append(low)
            continue
        if low in _SELF_ID_STOP_WORDS or low in _SUGGEST_TOPIC_WORDS or _SUGGEST_ORG_REJECT.search(bare_no_dot):
            break
        if require_capitalized and bare_no_dot[0].islower():
            break
        # Reject lowercase 2nd/3rd word unless it's immediately after "my name is" with lowercase ASR
        if idx >= 1 and bare_no_dot.islower() and not (tokens[0].islower() and idx == 1):
            break
        kept.append(bare_no_dot.title() if bare_no_dot.islower() else bare_no_dot)
        if len([k for k in kept if k.rstrip(".").lower() not in _SELF_ID_HONORIFICS]) >= 3:
            break
    return kept


def extract_self_identification(text: str) -> Optional[Dict[str, Any]]:
    """
    Extracts a speaker self-identification (monastic title + name, or full lay name)
    from transcript turn text while filtering out narrative quotes and filler words.
    """
    if not text or not isinstance(text, str):
        return None
    cleaned = " ".join(html.unescape(text).split()).strip()
    if not cleaned:
        return None

    # 1. Monastic / titled self-identification (highest precision)
    for m in _SELF_ID_MONASTIC_RE.finditer(cleaned):
        prefix_ctx = cleaned[max(0, m.start() - 32) : m.start() + 1]
        if _SELF_ID_QUOTED_PREFIX.search(prefix_ctx):
            continue
        raw_title = m.group(1).lower()
        norm_title = _SELF_ID_TITLE_NORMALIZATION.get(raw_title, raw_title.title())
        raw_tokens = m.group(2).strip(" .,!?;:\"'").split()
        kept_tokens: List[str] = []
        for idx, tok in enumerate(raw_tokens):
            bare = tok.strip(".,!?;:\"'")
            if bare.lower().endswith(("'s", "\u2019s")):
                break
            low = bare.lower()
            if not bare or len(bare) < 2:
                break
            if low in _SELF_ID_STOP_WORDS or low in _SUGGEST_TOPIC_WORDS:
                break
            if idx == 1 and not bare[0].isupper() and bare.lower() == bare:
                break
            kept_tokens.append(bare.title() if bare.islower() else bare)
        if not kept_tokens:
            continue
        cand_name = f"{norm_title} {' '.join(kept_tokens)}"
        slug_cand, disp_cand = identify_primary_teacher(cand_name)
        if slug_cand != "unknown_teacher":
            return {
                "display_name": disp_cand,
                "slug": slug_cand,
                "role": "monastic_primary",
                "confidence": 0.94,
                "kind": "monastic_self_id",
                "evidence": m.group(0).strip(" ,.;:!?\"'"),
            }
        return {
            "display_name": cand_name,
            "slug": clean_slug(cand_name),
            "role": "monastic_primary",
            "confidence": 0.90,
            "kind": "monastic_self_id",
            "evidence": m.group(0).strip(" ,.;:!?\"'"),
        }

    # 2. Lay / full-name self-identification ("My [full] name is First [de] Last")
    for m in _SELF_ID_LAY_RE.finditer(cleaned):
        prefix_ctx = cleaned[max(0, m.start() - 32) : m.start() + 1]
        if _SELF_ID_QUOTED_PREFIX.search(prefix_ctx):
            continue
        kept = _clean_lay_name_tokens(m.group(1))
        non_hon = [k for k in kept if k.rstrip(".").lower() not in _SELF_ID_HONORIFICS]
        if not non_hon:
            continue
        if len(non_hon) >= 2:
            full_name = " ".join(kept)
            return {
                "display_name": full_name,
                "slug": clean_slug(full_name),
                "role": "lay_teacher",
                "confidence": 0.82,
                "kind": "lay_full_name_self_id",
                "evidence": m.group(0).strip(" ,.;:!?\"'"),
            }
        # Single-word name: surface as low-confidence suggestion only (never auto-apply)
        first_raw = m.group(1).strip().split()[0].strip(".,!?;:\"'")
        if first_raw and first_raw[0].isupper():
            return {
                "display_name": non_hon[0],
                "slug": clean_slug(non_hon[0]),
                "role": "lay_teacher",
                "confidence": 0.55,
                "kind": "single_name_hint",
                "evidence": m.group(0).strip(" ,.;:!?\"'"),
            }

    # 3. Greeting + "I'm / I am / this is <Capitalized First> <Capitalized Last>"
    for m in _SELF_ID_GREETING_IAM_RE.finditer(cleaned):
        prefix_ctx = cleaned[max(0, m.start() - 32) : m.start() + 1]
        if _SELF_ID_QUOTED_PREFIX.search(prefix_ctx):
            continue
        raw_span = m.group(1).strip(" .,!?;:\"'")
        kept = _clean_lay_name_tokens(raw_span, require_capitalized=True)
        non_hon = [k for k in kept if k.rstrip(".").lower() not in _SELF_ID_HONORIFICS]
        if len(non_hon) >= 2:
            full_name = " ".join(kept)
            return {
                "display_name": full_name,
                "slug": clean_slug(full_name),
                "role": "lay_teacher",
                "confidence": 0.80,
                "kind": "lay_greeting_self_id",
                "evidence": m.group(0).strip(" ,.;:!?\"'"),
            }

    return None


def _normalize_teacher_text(text: str) -> str:
    """Fold diacritics, lowercase, and replace underscores for teacher pattern matching."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    ascii_folded = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return ascii_folded.lower().replace("_", " ")


def identify_all_teachers(text: str) -> List[Tuple[str, str]]:
    """Identifies all matching teachers from text metadata (KNOWN_TEACHERS + dynamic monastic fallback)."""
    lower_text = _normalize_teacher_text(text)
    results: List[Tuple[str, str]] = []
    seen = set()
    known_tokens = set()
    for teacher in KNOWN_TEACHERS:
        for pattern in teacher["patterns"]:
            m = re.search(pattern, lower_text)
            if m:
                slug = teacher["slug"]
                if slug not in seen and slug != "unknown_teacher":
                    seen.add(slug)
                    results.append((slug, teacher["display_name"]))
                    for tok in slug.split("_"):
                        if len(tok) >= 3:
                            known_tokens.add(tok)
                    for tok in re.findall(r"[a-z]{3,}", m.group(0)):
                        known_tokens.add(tok)
                break

    for dyn_slug, dyn_display in extract_dynamic_monastic_teachers(text):
        if dyn_slug in seen:
            continue
        parts = [p for p in dyn_slug.split("_") if len(p) >= 2]
        tail_tokens = parts[2:] if dyn_slug.startswith("rev_sr_") else parts[1:]
        if tail_tokens and all(t in known_tokens for t in tail_tokens):
            continue
        seen.add(dyn_slug)
        results.append((dyn_slug, dyn_display))
    return results


def identify_primary_teacher(text: str) -> Tuple[str, str]:
    """Identifies teacher from text metadata (KNOWN_TEACHERS first, then dynamic monastic fallback)."""
    lower_text = _normalize_teacher_text(text)
    for teacher in KNOWN_TEACHERS:
        for pattern in teacher["patterns"]:
            if re.search(pattern, lower_text):
                return teacher["slug"], teacher["display_name"]
    dynamic = extract_dynamic_monastic_teachers(text)
    if dynamic:
        return dynamic[0]
    return "unknown_teacher", "Unknown Teacher"


MONTH_MAP = {
    "january": "01", "jan": "01",
    "february": "02", "feb": "02",
    "march": "03", "mar": "03",
    "april": "04", "apr": "04",
    "may": "05",
    "june": "06", "jun": "06",
    "july": "07", "jul": "07",
    "august": "08", "aug": "08",
    "september": "09", "sep": "09", "sept": "09",
    "october": "10", "oct": "10",
    "november": "11", "nov": "11",
    "december": "12", "dec": "12",
}

NON_ENGLISH_PATTERNS = [
    r"\b(?:in\s+)?thai(?!\s+(?:forest|tradition|monaster\w*|monk\w*|sangha|buddhis\w*))(?:\s+language)?\b",
    r"\b(?:with\s+)?sinhalese(?:\s+translation)?\b",
    r"\b(?:in\s+)?sinhala(?:\s+language)?\b",
    r"\b(?:in\s+)?indonesian(?:\s+language)?\b",
    r"\b(?:in\s+)?chinese(?:\s+language)?\b",
    r"\bmandarin\b",
    r"\bcantonese\b",
    r"\bvietnamese\b",
    r"\bburmese\b",
    r"\bwith\s+\w+\s+translation\b",
    r"[\u0e00-\u0e7f]",  # Thai Unicode range
    r"[\u4e00-\u9fff]",  # Chinese Unicode range
    r"[\u0d80-\u0dff]",  # Sinhala Unicode range
]
_NON_ENGLISH_REGEX = re.compile("|".join(NON_ENGLISH_PATTERNS), re.IGNORECASE)


def is_english_talk(title: str) -> bool:
    """Returns True if the talk title does not indicate non-English language or translation."""
    return not bool(_NON_ENGLISH_REGEX.search(title))


def clean_slug(text: str) -> str:
    """
    Normalizes unicode strings (e.g. Pali diacritics: ā -> a, ṇ -> n, ḍ -> d)
    into clean, lowercase, underscore-separated ASCII slugs.
    """
    text = html.unescape(text)
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii")
    lowered = ascii_only.lower()
    slug = re.sub(r"[^a-z0-9]+", "_", lowered)
    return slug.strip("_")


to_ascii_slug = clean_slug  # Backward-compatible alias


def extract_talk_date_info(title: str, upload_date: str) -> Tuple[str, str, str]:
    """
    Extracts `(year, yyyy-mm-dd, date_source)` for a talk.
    Prioritizes explicit dates embedded in the title (including DD-MM-YYYY and
    DD Month YYYY) over upload_date so backfilled/re-uploaded talks keep their
    true talk date. `date_source` is one of:
    'title_full', 'title_month', 'title_year', 'upload_date', or 'unknown'.
    """
    title = html.unescape(title or "")

    # 1a. Explicit full date in title: e.g. 15 August 2001, 26th April 2003, 27 November 2025
    m_full_date = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(19\d\d|20\d\d)\b", title)
    if m_full_date:
        day = m_full_date.group(1).zfill(2)
        mon_name = m_full_date.group(2).lower()
        yr = m_full_date.group(3)
        if mon_name in MONTH_MAP:
            return yr, f"{yr}-{MONTH_MAP[mon_name]}-{day}", "title_full"

    # 1b. Explicit numeric DD-MM-YYYY / DD/MM/YYYY / DD.MM.YYYY in title (e.g. | 13-11-2011)
    m_dmy = re.search(r"(?:^|[\s|_\-])(0?[1-9]|[12]\d|3[01])[-/.](0?[1-9]|1[0-2])[-/.](19\d\d|20\d\d)(?:$|[\s|_\-.])", title)
    if m_dmy:
        day = m_dmy.group(1).zfill(2)
        mon = m_dmy.group(2).zfill(2)
        yr = m_dmy.group(3)
        return yr, f"{yr}-{mon}-{day}", "title_full"

    # 1c. Explicit ISO YYYY-MM-DD in title
    m_ymd = re.search(r"(?:^|[\s|_\-])(19\d\d|20\d\d)-(0?[1-9]|1[0-2])-(0?[1-9]|[12]\d|3[01])(?:$|[\s|_\-.])", title)
    if m_ymd:
        yr = m_ymd.group(1)
        mon = m_ymd.group(2).zfill(2)
        day = m_ymd.group(3).zfill(2)
        return yr, f"{yr}-{mon}-{day}", "title_full"

    # 2a. Month + Year: e.g. November 2011, October 2013
    m_mon_yr = re.search(r"\b([A-Za-z]+)\s+(19\d\d|20\d\d)\b", title)
    if m_mon_yr:
        mon_name = m_mon_yr.group(1).lower()
        yr = m_mon_yr.group(2)
        if mon_name in MONTH_MAP:
            return yr, f"{yr}-{MONTH_MAP[mon_name]}-01", "title_month"

    # 2b. Year + Month: e.g. 2026 June | Weekend Meditation Retreat
    m_yr_mon = re.search(r"\b(19\d\d|20\d\d)\s+([A-Za-z]+)\b", title)
    if m_yr_mon:
        yr = m_yr_mon.group(1)
        mon_name = m_yr_mon.group(2).lower()
        if mon_name in MONTH_MAP:
            return yr, f"{yr}-{MONTH_MAP[mon_name]}-01", "title_month"

    # 3. Series or title starting with year: e.g. 2017 Rains Retreat, 1997 9 Day Retreat
    m_start_yr = re.match(r"^(19\d\d|20\d\d)\b", title)
    if m_start_yr:
        yr = m_start_yr.group(1)
        if upload_date and len(upload_date) == 8 and upload_date.startswith(yr):
            return yr, f"{yr}-{upload_date[4:6]}-{upload_date[6:8]}", "title_year"
        return yr, f"{yr}-01-01", "title_year"

    # 4. Standalone year at end of title: e.g. ... | 1997
    m_end_yr = re.search(r"\|\s*(19\d\d|20\d\d)\s*$", title)
    if m_end_yr:
        yr = m_end_yr.group(1)
        if upload_date and len(upload_date) == 8 and upload_date.startswith(yr):
            return yr, f"{yr}-{upload_date[4:6]}-{upload_date[6:8]}", "title_year"
        return yr, f"{yr}-01-01", "title_year"

    # Fallback to upload_date
    clean_up = re.sub(r"[^0-9]", "", upload_date or "")
    if len(clean_up) >= 8:
        yr = clean_up[:4]
        return yr, f"{yr}-{clean_up[4:6]}-{clean_up[6:8]}", "upload_date"
    if len(clean_up) >= 4:
        yr = clean_up[:4]
        return yr, yr, "upload_date"
    return "unknown_year", "unknown_year", "unknown"


def extract_year_and_date(title: str, upload_date: str) -> Tuple[str, str]:
    """
    Extracts the true talk year and yyyy-mm-dd date prefix.
    Detects dates or years in the title for older releases / backfilled talks,
    falling back to upload_date.
    """
    yr, d_prefix, _ = extract_talk_date_info(title, upload_date)
    return yr, d_prefix


def parse_episode_metadata(title: str, upload_date: str) -> Tuple[str, str, str]:
    """
    Parses an episode title into a (year, series_folder, clean_filename) tuple.
    Extracts true talk year, series, part tags (padded), and normalized ASCII slug.
    """
    title = html.unescape(title)
    talk_year, date_prefix = extract_year_and_date(title, upload_date)

    m_fraction = re.search(r"^(.*?)\s*\((\d+)/(\d+)\)(.*)$", title)
    m_part = re.search(r"^(.*?)\s*-\s*Part\s+(\d+)/(\d+)(.*)$", title, re.IGNORECASE)
    m_lead_frac = re.search(r"^(.*?)\|\s*(\d+)/(\d+)\s+(Retreat.*)$", title, re.IGNORECASE)
    m_day = re.search(r"^(.*?\bRetreat\b)\s*-\s*Day\s+(\d+)(.*)$", title, re.IGNORECASE)

    if m_fraction:
        series_raw, cur_str, total_str, remainder = m_fraction.groups()
        pad = len(total_str)
        part_tag = f"{cur_str.zfill(pad)}_{total_str}"
        series_folder = clean_slug(series_raw.replace("|", " "))
        remainder_slug = clean_slug(remainder)
        parts = [date_prefix, series_folder, part_tag, remainder_slug]
        filename = "_".join(p for p in parts if p)
        return talk_year, series_folder, filename

    if m_part:
        series_raw, cur_str, total_str, remainder = m_part.groups()
        pad = len(total_str)
        part_tag = f"part_{cur_str.zfill(pad)}_{total_str}"
        series_folder = clean_slug(series_raw.replace("|", " "))
        remainder_slug = clean_slug(remainder)
        parts = [date_prefix, series_folder, part_tag, remainder_slug]
        filename = "_".join(p for p in parts if p)
        return talk_year, series_folder, filename

    if m_lead_frac:
        pre_series, cur_str, total_str, post_series = m_lead_frac.groups()
        pad = len(total_str)
        part_tag = f"{cur_str.zfill(pad)}_{total_str}"
        series_folder = clean_slug(f"{pre_series} {post_series}")
        parts = [date_prefix, series_folder, part_tag]
        filename = "_".join(p for p in parts if p)
        return talk_year, series_folder, filename

    if m_day:
        series_raw, day_str, remainder = m_day.groups()
        part_tag = f"day_{day_str.zfill(2)}"
        series_folder = clean_slug(series_raw.replace("|", " "))
        remainder_slug = clean_slug(remainder)
        parts = [date_prefix, series_folder, part_tag, remainder_slug]
        filename = "_".join(p for p in parts if p)
        return talk_year, series_folder, filename

    clean_title = clean_slug(title)
    parts = [date_prefix, clean_title]
    filename = "_".join(p for p in parts if p)
    return talk_year, "standalone", filename


_PART_WORD_TO_INT = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_PART_NUM_TOKEN_RE = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)"


def _parse_part_number_token(token: str) -> Optional[int]:
    """Parses a numeric digit string or word ('one'..'ten') into a positive integer."""
    low = (token or "").strip().lower()
    if low.isdigit():
        val = int(low)
        return val if val > 0 else None
    return _PART_WORD_TO_INT.get(low)


def _clean_series_title(raw: str) -> str:
    """Normalizes whitespace and strips trailing separators from a parsed series title."""
    cleaned = re.sub(r"\s+", " ", raw).strip()
    cleaned = re.sub(r"[\s|:\-–—]+$", "", cleaned).strip()
    cleaned = re.sub(r"\s*\|\s*", " | ", cleaned)
    return cleaned


def parse_series_info(title: str, upload_date: str = "") -> Optional[Dict[str, Any]]:
    """
    Extracts structured talk series metadata from an episode title and upload date.
    Returns None for standalone talks, or a dict with:
      - series_title: Human-readable series name
      - base_slug: Normalized ASCII slug of the series name (without teacher/part)
      - part_number: Integer part/day number
      - expected_parts: Integer total parts if known (e.g. from 1/N), else None
      - talk_year: Extracted true talk year (int or None)
      - talk_date: Extracted true talk date yyyy-mm-dd (or year string)
      - date_source: 'title_full' | 'title_month' | 'title_year' | 'upload_date' | 'unknown'
      - is_retreat: True if this is a retreat / rains series (event-anchored)
    """
    raw_title = html.unescape(title or "").strip()
    if not raw_title:
        return None

    talk_year_str, talk_date, date_source = extract_talk_date_info(raw_title, upload_date)
    talk_year = int(talk_year_str) if str(talk_year_str).isdigit() else None

    series_raw: Optional[str] = None
    part_num: Optional[int] = None
    total_num: Optional[int] = None
    force_retreat = False

    # 1. Leading fraction inside retreat/dated series title:
    #    "2016 June | 1/26 Sutta Retreat - ..." or "2016 June | 18/26. AN5.162 ..."
    m_lead_frac = re.search(r"^(.*?)\|\s*(\d+)/(\d+)\.?\s+(.*)$", raw_title, re.IGNORECASE)
    if m_lead_frac:
        pre_chk, cur_chk, tot_chk, post_chk = m_lead_frac.groups()
        c_val, t_val = int(cur_chk), int(tot_chk)
        has_retreat_or_ym = bool(
            re.search(r"\b(19\d\d|20\d\d|retreat|rains)\b", pre_chk, re.IGNORECASE)
            or re.search(r"\bRetreat\b", post_chk, re.IGNORECASE)
        )
        if not (has_retreat_or_ym and 1 <= c_val <= t_val and t_val >= 2):
            m_lead_frac = None

    # 2. "(part X of Y [and final episode])" or bare "Part X of Y"
    m_part_of = re.search(
        rf"^(.*?)(?:"
        rf"\(\s*part\s+({_PART_NUM_TOKEN_RE})\s+of\s+({_PART_NUM_TOKEN_RE})(?:\s+and\s+final\s+episode)?\s*\)"
        rf"|(?:\s*[-–—:]\s*|\s+)part\s+({_PART_NUM_TOKEN_RE})\s+of\s+({_PART_NUM_TOKEN_RE})(?:\s+and\s+final\s+episode)?\b"
        rf")(.*)$",
        raw_title,
        re.IGNORECASE,
    )
    # 3. "(X/Y)" or "(part X/Y)"
    m_fraction = re.search(r"^(.*?)\s*\(\s*(?:part\s+)?(\d+)/(\d+)\s*\)(.*)$", raw_title, re.IGNORECASE)
    # 4. "- Part X/Y" or "Part X/Y"
    m_part_frac = re.search(
        r"^(.*?)(?:\s*[-–—]\s*|\s*\(\s*|\s+)part\s+(\d+)/(\d+)\s*\)?(.*)$",
        raw_title,
        re.IGNORECASE,
    )
    # 5. Unparenthesized retreat/series fraction: "2021 April | 9 Day Meditation Retreat 19/19 | ..."
    m_bare_frac = re.search(
        r"^(.*?)(?<![/\d])(\d{1,2})/(\d{1,2})(?![/\d])\s*(?=\||$|\.|,|[-–—])(.*)$",
        raw_title,
    )
    if m_bare_frac:
        b_pre, b_cur, b_tot, _b_post = m_bare_frac.groups()
        bc, bt = int(b_cur), int(b_tot)
        has_series_ctx = bool(
            re.search(r"\b(retreat|rains|series|workshop|session|sutta|meditation|talk|day)\b", b_pre, re.IGNORECASE)
        )
        if not (has_series_ctx and 1 <= bc <= bt and bt >= 2):
            m_bare_frac = None

    # 6. "Retreat [-] Day X", "Month YYYY Day X", or "YYYY Month - Day X"
    m_day = re.search(r"^(.*?\bRetreat\b)\s*[-–—]?\s*Day\s+(\d+)(.*)$", raw_title, re.IGNORECASE)
    m_mon_day = re.search(
        r"^((?:(?:19\d\d|20\d\d)\s+[A-Za-z-]+(?:\s*-\s*[A-Za-z-]+)?|[A-Za-z]+\s+\d{4}))\s*(?:[-–—]\s*|\s+)Day\s+(\d+)(.*)$",
        raw_title,
        re.IGNORECASE,
    )
    # 7. "(... part X)" or "- Part X" or "– Part X" or "Part X" (open-ended ongoing series)
    m_part_open = re.search(
        rf"^(.*?)(?:"
        rf"\(\s*(?:[^()]*?\s*[-–—]\s*)?part\s+({_PART_NUM_TOKEN_RE})(?:\s+and\s+final\s+episode)?\s*\)"
        rf"|(?:\s*[-–—:]\s*|\s+(?=\bpart\s+{_PART_NUM_TOKEN_RE}\b(?:\s*[?|]|$)))part\s+({_PART_NUM_TOKEN_RE})(?:\s+and\s+final\s+episode)?\b"
        rf")(.*)$",
        raw_title,
        re.IGNORECASE,
    )

    if m_lead_frac:
        pre_series, cur_str, total_str, post_series = m_lead_frac.groups()
        # Extract shared retreat anchor when title follows "YYYY Month | N/M ... Retreat"
        m_retreat_head = re.match(
            r"^(?:Sutta\s+Retreat|(?:Nine|9)[\s-]+Day\s+(?:Sutta\s+|Meditation\s+)?Retreat|Weekend\s+(?:Meditation\s+)?Retreat|Rains\s+Retreat)\b",
            post_series.strip(),
            re.IGNORECASE,
        )
        if m_retreat_head:
            series_raw = f"{pre_chk.strip()} | {m_retreat_head.group(0).strip()}"
        elif re.search(r"\bSutta\s+Retreat\b", post_series, re.IGNORECASE):
            series_raw = f"{pre_series.strip()} | Sutta Retreat"
        elif re.search(r"\bRetreat\b", post_series, re.IGNORECASE):
            retreat_head = re.split(r"\s+[-–—]\s+|\s*\|\s*", post_series, maxsplit=1)[0]
            series_raw = f"{pre_series.strip()} | {retreat_head.strip()}"
        else:
            series_raw = pre_series.strip()
        part_num, total_num = int(cur_str), int(total_str)
        force_retreat = True
    elif m_part_of:
        raw_head, p1, t1, p2, t2, _ = m_part_of.groups()
        series_raw = raw_head
        part_num = _parse_part_number_token(p1 or p2)
        total_num = _parse_part_number_token(t1 or t2)
    elif m_fraction:
        series_raw, cur_str, total_str, _ = m_fraction.groups()
        part_num, total_num = int(cur_str), int(total_str)
    elif m_part_frac:
        series_raw, cur_str, total_str, _ = m_part_frac.groups()
        part_num, total_num = int(cur_str), int(total_str)
    elif m_bare_frac:
        series_raw, cur_str, total_str, _ = m_bare_frac.groups()
        part_num, total_num = int(cur_str), int(total_str)
    elif m_day:
        series_raw, day_str, remainder = m_day.groups()
        series_raw = re.sub(r"^\d{4}-\d{2}-\d{2}\s+", "", series_raw.strip())
        day_val = int(day_str)
        m_sub = re.search(r"\(\s*part\s+(\d+)\s*\)|\bTalk\s+(\d+)\b", remainder, re.IGNORECASE)
        sub_val = int(m_sub.group(1) or m_sub.group(2)) if m_sub else 0
        part_num = day_val * 100 + sub_val if sub_val else day_val
        total_num = None
        force_retreat = True
    elif m_mon_day:
        series_raw, day_str, remainder = m_mon_day.groups()
        day_val = int(day_str)
        m_sub = re.search(r"\(\s*part\s+(\d+)\s*\)|\bTalk\s+(\d+)\b", remainder, re.IGNORECASE)
        sub_val = int(m_sub.group(1) or m_sub.group(2)) if m_sub else 0
        part_num = day_val * 100 + sub_val if sub_val else day_val
        total_num = None
        force_retreat = True
    elif m_part_open:
        raw_head, p1, p2, _ = m_part_open.groups()
        series_raw = raw_head
        part_num = _parse_part_number_token(p1 or p2)
        total_num = None
    else:
        return None

    # Ignore degenerate single-talk fractions like "(1/1)"
    if part_num is None or (total_num is not None and (total_num < 2 or part_num < 1)):
        return None

    series_title = _clean_series_title(series_raw)
    if "|" in series_title and not force_retreat and not re.search(r"\b(retreat|rains)\b", series_title, re.IGNORECASE):
        head_before_pipe, tail_after_pipe = [p.strip() for p in series_title.split("|", 1)]
        if head_before_pipe and tail_after_pipe:
            t_slug_tail, _ = identify_primary_teacher(tail_after_pipe)
            if t_slug_tail and t_slug_tail != "unknown_teacher":
                series_title = _clean_series_title(head_before_pipe)
    if not series_title:
        return None

    base_slug = clean_slug(series_title)
    if not base_slug:
        return None

    is_retreat = force_retreat or bool(re.search(r"\b(retreat|rains)\b", series_title, re.IGNORECASE))
    return {
        "series_title": series_title,
        "base_slug": base_slug,
        "part_number": part_num,
        "expected_parts": total_num,
        "talk_year": talk_year,
        "talk_date": talk_date,
        "date_source": date_source,
        "is_retreat": is_retreat,
    }
