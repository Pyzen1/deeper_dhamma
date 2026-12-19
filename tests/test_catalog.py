"""
Unit tests for Monastic Teacher Catalog, Era Determination, and Episode Metadata Parsing.
"""

from deeper_dhamma.catalog import (
    ERA_ANALOG,
    ERA_EARLY_DIGITAL,
    ERA_HIGH_DEF,
    clean_slug,
    determine_era,
    extract_recording_year,
    extract_year_and_date,
    extract_talk_date_info,
    identify_all_teachers,
    identify_primary_teacher,
    is_english_talk,
    parse_episode_metadata,
    parse_series_info,
    to_ascii_slug,
)


def test_determine_era_boundaries():
    """Verifies acoustic era classifications based on recording year boundaries."""
    assert determine_era(1994) == ERA_ANALOG
    assert determine_era(2003) == ERA_ANALOG
    assert determine_era(2004) == ERA_EARLY_DIGITAL
    assert determine_era(2014) == ERA_EARLY_DIGITAL
    assert determine_era(2015) == ERA_HIGH_DEF
    assert determine_era(2026) == ERA_HIGH_DEF


def test_identify_primary_teacher():
    """Verifies primary teacher recognition from titles and filenames."""
    slug, name = identify_primary_teacher("2026-03-28_sutta_retreat_ajahn_brahmali.mp3")
    assert slug == "ajahn_brahmali"
    assert name == "Ajahn Brahmali"

    # Brahmavamso resolves to Ajahn Brahm
    slug, name = identify_primary_teacher("1997-05-23_jhana_ajahn_brahmavamso.mp3")
    assert slug == "ajahn_brahm"
    assert name == "Ajahn Brahm"

    # Brahm (not ali) resolves to Ajahn Brahm
    slug, name = identify_primary_teacher("Happiness and Peace - Ajahn Brahm")
    assert slug == "ajahn_brahm"

    # Ayya Vayama
    slug, name = identify_primary_teacher("The Four Noble Truths | Ayya Vayama")
    assert slug == "ayya_vayama"
    assert name == "Ayya Vayama"

    # Bhante Sujato
    slug, name = identify_primary_teacher("Early Buddhism Seminar - Bhante Sujato")
    assert slug == "bhante_sujato"
    assert name == "Bhante Sujato"

    # Unknown fallback
    slug, name = identify_primary_teacher("A Chanting Session by Visitors")
    assert slug == "unknown_teacher"
    assert name == "Unknown Teacher"


def test_identify_all_teachers_multi_speaker():
    """Verifies identification and deduplication of multiple teachers in titles."""
    title = "Guided Meditation Q&A - Ajahn Brahmali and Ayya Karunika (with Ajahn Brahmali)"
    teachers = identify_all_teachers(title)
    slugs = [t[0] for t in teachers]
    assert "ajahn_brahmali" in slugs
    assert "ayya_karunika" in slugs
    # Must be deduplicated (Brahmali only once)
    assert len(slugs) == 2


def test_is_english_talk_filter():
    """Verifies language filtering for English talks vs non-English translations."""
    assert is_english_talk("The Four Foundations of Mindfulness | Ajahn Brahm")
    assert is_english_talk("Meditation & Stillness 2026")

    # Non-English detection
    assert not is_english_talk("Meditation Workshop in Thai Language")
    assert not is_english_talk("Dhamma Talk with Sinhalese Translation")
    assert not is_english_talk("Retreat Talk in Sinhala")
    assert not is_english_talk("Introduction to Buddhism (Mandarin)")
    assert not is_english_talk("Chanting in Burmese")
    assert not is_english_talk("คำสอนเรื่องสมาธิ")  # Thai script
    assert not is_english_talk("禪修開示")  # Chinese script


def test_clean_slug_and_pali_normalization():
    """Verifies clean lowercase underscore-separated slug conversion and Pali diacritic stripping."""
    assert clean_slug("ānāpānasati") == "anapanasati"
    assert clean_slug("Jhāna Factors & Samādhi") == "jhana_factors_samadhi"
    assert clean_slug("Paṭiccasamuppāda: Dependent Origination") == "paticcasamuppada_dependent_origination"
    assert clean_slug("Special --- Characters &*! 123") == "special_characters_123"
    assert to_ascii_slug("Mettā Bhāvanā") == "metta_bhavana"


def test_extract_year_and_date_variants():
    """Verifies extraction of true recording date from title across backfilled release patterns."""
    # 1. Full date in title
    yr, d_str = extract_year_and_date("The Five Hindrances | 15 August 2001", "20200815")
    assert yr == "2001"
    assert d_str == "2001-08-15"

    yr, d_str = extract_year_and_date("Mindfulness of Mind - 26th April 2003", "20180426")
    assert yr == "2003"
    assert d_str == "2003-04-26"

    # 2. Month + Year
    yr, d_str = extract_year_and_date("Bodhinyana Retreat - November 2011", "20201101")
    assert yr == "2011"
    assert d_str == "2011-11-01"

    # 3. Year at title start
    yr, d_str = extract_year_and_date("2017 Rains Retreat Day 01", "20170710")
    assert yr == "2017"
    assert d_str == "2017-07-10"

    # 4. Fallback to upload_date
    yr, d_str = extract_year_and_date("Friday Night Talk", "20240510")
    assert yr == "2024"
    assert d_str == "2024-05-10"


def test_parse_episode_metadata_clean_output():
    """Verifies episode metadata parsing into year, series folder, and filename."""
    year, series, stem = parse_episode_metadata(
        "1994 Rains Retreat (01/12) Foundations of Jhana | Ajahn Brahm",
        "19940506",
    )
    assert year == "1994"
    assert "rains_retreat" in series
    assert stem.startswith("1994-05-06_")
    assert "foundations_of_jhana" in stem


def test_extract_talk_date_info_numeric_and_upload_fallback():
    """Verifies DD-MM-YYYY and YYYY-MM-DD in titles override backfilled upload_date."""
    yr, d_str, src = extract_talk_date_info(
        "MN10 Satipatthana Sutta - Part 1/3 | Ajahn Brahmali | 13-11-2011",
        "20191220",
    )
    assert yr == "2011"
    assert d_str == "2011-11-13"
    assert src == "title_full"

    yr2, d_str2, src2 = extract_talk_date_info("Friday Night Talk | 2016-05-08", "20200101")
    assert yr2 == "2016"
    assert d_str2 == "2016-05-08"
    assert src2 == "title_full"


def test_parse_series_info_patterns():
    """Verifies multi-part series parsing across 1/N, Part X/Y, part X of Y, Retreat Day, and open-ended parts."""
    s1 = parse_series_info("2026 Rains Retreat (2/12) | The One Event That Matters | Ajahn Brahm", "20260916")
    assert s1 is not None
    assert s1["series_title"] == "2026 Rains Retreat"
    assert s1["part_number"] == 2
    assert s1["expected_parts"] == 12
    assert s1["is_retreat"] is True

    s2 = parse_series_info("DN15: Mahanidana Sutta (part 1 of 2) | Ajahn Brahmavamso | 08-05-2016", "20190814")
    assert s2 is not None
    assert s2["series_title"] == "DN15: Mahanidana Sutta"
    assert s2["part_number"] == 1
    assert s2["expected_parts"] == 2
    assert s2["talk_year"] == 2016
    assert s2["talk_date"] == "2016-05-08"
    assert s2["is_retreat"] is False

    s3 = parse_series_info("DN1: Brahmajala Sutta - Part 4 | Ajahn Brahmali | 14-11-2021", "20211118")
    assert s3 is not None
    assert s3["series_title"] == "DN1: Brahmajala Sutta"
    assert s3["part_number"] == 4
    assert s3["expected_parts"] is None

    # Unparenthesized fraction, bare Part X of Y, en-dash + Roman/word parts, and anthology parenthetical
    s4 = parse_series_info("2021 April | 9 Day Meditation Retreat 19/19 | Ajahn Brahmavamso", "20210420")
    assert s4 is not None
    assert s4["series_title"] == "2021 April | 9 Day Meditation Retreat"
    assert s4["part_number"] == 19
    assert s4["expected_parts"] == 19
    assert s4["is_retreat"] is True

    s5 = parse_series_info("2016 June | 18/26. AN5.162 Removing Resentment | Ajahn Brahmali", "20160620")
    assert s5 is not None
    assert s5["series_title"] == "2016 June"
    assert s5["part_number"] == 18
    assert s5["expected_parts"] == 26
    assert s5["is_retreat"] is True

    s6 = parse_series_info("Right Stillness Workshop I \u2013 Part 1 | 26 November 2022 | Ajahn Brahmali", "20221130")
    assert s6 is not None
    assert s6["series_title"] == "Right Stillness Workshop I"
    assert s6["part_number"] == 1
    assert s6["expected_parts"] is None

    s7 = parse_series_info("The Ten Paramis - Part Two | Ajahn Nyanadhammo", "20190313")
    assert s7 is not None
    assert s7["series_title"] == "The Ten Paramis"
    assert s7["part_number"] == 2

    s8 = parse_series_info("Word of the Buddha (anthology - part 1) | Ajahn Brahmavamso | 27-11-2016", "20161128")
    assert s8 is not None
    assert s8["series_title"] == "Word of the Buddha"
    assert s8["part_number"] == 1

    # Degenerate 1/1 is not a multi-part series
    assert parse_series_info("Vesak 2020: Let's Make A Vesak Aspiration (1/1) | Ajahn Brahmali | 8 May 2020", "20210114") is None
    assert parse_series_info("Happiness and Peace | Ajahn Brahm", "20240101") is None


def test_is_english_talk_allows_thai_forest_tradition_talks():
    """English talks referencing the Thai Forest Tradition must not be rejected as non-English."""
    from deeper_dhamma.catalog import is_english_talk

    assert is_english_talk("The Thai Forest Tradition: A Modern Buddhist Renaissance | Steven Towler") is True
    assert is_english_talk("Venerable Kassapa | Thai Tradition Sources | Monday Night Meditation") is True
    assert is_english_talk("Dhamma Talk in Thai | Ajahn Brahm") is False
    assert is_english_talk("Finding Meaning in Uncertainty (talk with a Chinese translator) | Ajahn Brahmavamso") is False


def test_identify_bswa_teachers_diacritics_and_pali_false_positive_guards():
    """Verifies diacritic folding, BSWA monastic/lay additions, and Pali word guards."""
    from deeper_dhamma.catalog import identify_all_teachers, identify_primary_teacher

    # Diacritic folding and spelling variants
    assert identify_primary_teacher("Mindfulness | Venerable Rādha | 2024") == ("venerable_radha", "Venerable Radha")
    assert identify_primary_teacher("Clarity | Venerable Jhāyako") == ("venerable_jhayako", "Venerable Jhayako")
    assert identify_primary_teacher("Restoring the Sangha - Ayya Tathālokā") == ("ayya_tathaaloka", "Ayya Tathaaloka")
    assert identify_all_teachers("Opening Talk | Venerables Candā and Upekkhā") == [
        ("ajahn_canda", "Ajahn Canda"),
        ("venerable_upekkha", "Venerable Upekkha"),
    ]
    assert identify_primary_teacher("Power of the Mind | Ajahn Brahamvamso") == ("ajahn_brahm", "Ajahn Brahm")
    assert identify_primary_teacher("Friday Meditation | AjahnBrahm") == ("ajahn_brahm", "Ajahn Brahm")
    assert identify_primary_teacher("Friday Guided Meditation | Ajahn Brahmi") == ("ajahn_brahm", "Ajahn Brahm")

    # New BSWA monastics & lay teachers
    assert identify_primary_teacher("Wise Attention | Ajahn Nyanadhammo") == ("ajahn_nyanadhammo", "Ajahn Nyanadhammo")
    assert identify_primary_teacher("Mindfulness | Ajahn Sampasadana") == ("ajahn_sampasadana", "Ajahn Sampasadana")
    assert identify_primary_teacher("Helpful | Venerable Jenti") == ("ajahn_jenti", "Ajahn Jenti")
    assert identify_primary_teacher("Giving From The Heart - Bhikkhu Mettaji") == ("venerable_mettaji", "Venerable Mettaji")
    assert identify_primary_teacher("Sutta Q&A | Venerable Patipada") == ("venerable_patipada", "Venerable Patipada")
    assert identify_primary_teacher("Re-normalisation | Denis Sheppard | BM") == ("dennis_sheppard", "Dennis Sheppard")
    assert identify_primary_teacher("Meditation | Steven Towler") == ("steven_towler", "Steven Towler")
    assert identify_primary_teacher("Right View | Viveka | The Armadale Meditation Group") == ("upasika_viveka", "Upasika Viveka")
    assert identify_primary_teacher("Inner Peace | Sandra Henville") == ("sandra_henville", "Sandra Henville")

    # Common Pali words in talk subjects must NOT trigger false-positive teacher attribution
    assert identify_primary_teacher("On Upekkha and Equanimity | 12 May 2020") == ("unknown_teacher", "Unknown Teacher")
    assert identify_primary_teacher("The Patipada of Practice | Guided Talk") == ("unknown_teacher", "Unknown Teacher")
    assert identify_primary_teacher("Nirodha and Cessation | Friday Evening") == ("unknown_teacher", "Unknown Teacher")
    assert identify_primary_teacher("On Viveka (Seclusion) | Meditation") == ("unknown_teacher", "Unknown Teacher")


def test_dynamic_monastic_discovery_suggestions_and_indonesian_filter():
    """Verifies Tier 1 dynamic monastic extraction, Indonesian exclusion, and Tier 2 lay suggestions."""
    from deeper_dhamma.catalog import (
        extract_dynamic_monastic_teachers,
        identify_all_teachers,
        identify_primary_teacher,
        is_english_talk,
        suggest_speaker_from_title,
    )

    # Canonical BSWA additions
    assert identify_primary_teacher("Blessings | Ajahn Brahn") == ("ajahn_brahm", "Ajahn Brahm")
    assert identify_primary_teacher("Change Happens | Ajahn Appi") == ("ajahn_appicchato", "Ajahn Appicchato")
    assert identify_primary_teacher("Five Spiritual Faculties | Ajahn Jagaro | 22 March 1992") == ("ajahn_jagaro", "Ajahn Jagaro")
    assert identify_primary_teacher("Bhante Pasado | Escape The Pressure") == ("venerable_pasado", "Venerable Pasado")
    assert identify_primary_teacher("Bhante Arranavihari | Peaceful Meditation") == ("bhante_aranavihari", "Bhante Aranavihari")
    assert identify_primary_teacher("Ajahn Brahm's One Day Meditation Retreat") == ("ajahn_brahm", "Ajahn Brahm")
    assert identify_primary_teacher("Ajahn Sannagui [Santaguy] | The Armadale Meditation Group") == ("ajahn_brahm", "Ajahn Brahm")
    assert identify_primary_teacher("Venerable JR | Preparing For Meditation") == ("venerable_jhanarato", "Venerable Jhanarato")

    # Tier 1 dynamic single-word and two-word monastics
    assert identify_primary_teacher("Cultivating the One that Knows | Ajahn Cattamalo | 17 January 2026") == ("ajahn_cattamalo", "Ajahn Cattamalo")
    assert identify_primary_teacher("Loving Kindness | Sayalay Sabbamitta | The Boundless Meditation Group") == ("sayalay_sabbamitta", "Sayalay Sabbamitta")
    assert identify_primary_teacher("Meditating with Wisdom | Ajahn Yiu") == ("ajahn_yiu", "Ajahn Yiu")
    assert identify_primary_teacher("Knowing Your True Nature | Bhante Nyaninda") == ("bhante_nyaninda", "Bhante Nyaninda")
    assert identify_primary_teacher("What Is Mindfulness | Venerable Damita") == ("venerable_damita", "Venerable Damita")
    assert identify_primary_teacher("Laughing Wisdom | Venerable Akincana") == ("venerable_akincana", "Venerable Akincana")
    assert identify_primary_teacher("Dhammaloka Book Club: \u201dEverything Arises, Everything Falls Away\u201d | Ven Vippassako") == ("venerable_vippassako", "Venerable Vippassako")
    assert identify_primary_teacher("Finding Peace Amidst War | Bhante Thithidhammo") == ("bhante_thithidhammo", "Bhante Thithidhammo")
    assert identify_primary_teacher("The Life and Legacy of Master Hsing Yun | Venerable Juefang") == ("venerable_juefang", "Venerable Juefang")
    assert identify_primary_teacher("The Heart That Knows Generosity | Ajahn Katapunno") == ("ajahn_katapunno", "Ajahn Katapunno")
    assert identify_primary_teacher("Friday Night Guided Meditation | Rev Sr Visuddha | 9 August 2013") == ("rev_sr_visuddha", "Rev. Sr. Visuddha")
    assert identify_primary_teacher("Noble Eightfold Path | Venerable Fa Xun") == ("venerable_fa_xun", "Venerable Fa Xun")
    assert identify_primary_teacher("Greed | Venerable Thubten Drolma") == ("venerable_thubten_drolma", "Venerable Thubten Drolma")
    assert identify_primary_teacher("How To Approach Our Fear Of Missing Out | Venerable Robina Courtin") == ("venerable_robina_courtin", "Venerable Robina Courtin")
    assert identify_primary_teacher("Bhikkhu Bodhi's Message to Opening of the 9th GCB in Perth") == ("bhikkhu_bodhi", "Bhikkhu Bodhi")
    assert identify_all_teachers("Peace in a Conflicted World | Ayya Medhanandi and Ayya Nimmala | 9 November 2024") == [
        ("ayya_medhanandi", "Ayya Medhanandi"),
        ("ayya_nimmala", "Ayya Nimmala"),
    ]

    # False-positive guards
    assert identify_primary_teacher("International Bhikkhuni Day 2023 | Sakyadhita WA Group") == ("unknown_teacher", "Unknown Teacher")
    assert identify_primary_teacher("Courageous Decision-Making: Bhikkhuni Ordination | 23 October 2009") == ("unknown_teacher", "Unknown Teacher")
    assert identify_primary_teacher("Venerable's Speaking on Mindfulness at Berkeley Buddhist Temple") == ("unknown_teacher", "Unknown Teacher")
    assert extract_dynamic_monastic_teachers("Teachings of Ajahn Chah") == []
    assert identify_primary_teacher("Stories of Venerable Sariputta") == ("unknown_teacher", "Unknown Teacher")
    assert identify_primary_teacher("2020-01-16_venerable_pannavuddho_working_to_be_a_better_person.mp3") == (
        "venerable_pannavuddho",
        "Venerable Pannavuddho",
    )
    # Known tail deduplication prevents duplicate dynamic entry alongside Ayya Tathaaloka
    assert identify_all_teachers("Restoring the Sangha - Ayya Tathaloka") == [("ayya_tathaaloka", "Ayya Tathaaloka")]
    assert extract_dynamic_monastic_teachers("") == []

    # Indonesian non-English filter
    assert is_english_talk("Exemplary Life of a Forest Monk (in Indonesian Language) | Ehipassiko Foundation") is False

    # Tier 2 lay-guest suggestions
    assert suggest_speaker_from_title("Guest Speaker Dr Geoff Gallop | 24 August 2018") == "Dr Geoff Gallop"
    assert suggest_speaker_from_title("Guest Speaker Dr. David Joske | 28 September  2018") == "Dr. David Joske"
    assert suggest_speaker_from_title("Dharma in Daily Life | Glenda Lee") == "Glenda Lee"
    assert suggest_speaker_from_title("Chris Lafrentz | Breath Meditation | The Armadale Meditation Group") == "Chris Lafrentz"
    assert suggest_speaker_from_title("Interview with Maureen Barton - BSWA 50th Anniversary Edition | 4 June 2023") == "Maureen Barton"
    assert suggest_speaker_from_title("Buddhist Compassion Relief | Dr Lydia See | Tzu Chi Foundation | 11 October 2024") == "Dr Lydia See"
    assert suggest_speaker_from_title("Mahaparinibbana Sutta | Sylvia Bay | 24 November 2024") == "Sylvia Bay"
    assert suggest_speaker_from_title("Community Night | 16 August 2019") is None
    assert suggest_speaker_from_title("Courageous Decision-Making: Bhikkhuni Ordination | 23 October 2009") is None
    assert suggest_speaker_from_title("2006 Nepal and India Pilgrimage - 03") is None
