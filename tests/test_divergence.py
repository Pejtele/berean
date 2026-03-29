from berean.core.divergence import check_divergence, get_divergences, divergence_stats


def _seed_divergences(db):
    db.execute("""INSERT INTO divergences
        (reference, category, mt_reading, lxx_reading, dss_witness, nt_follows, scholarly_consensus)
        VALUES ('DEU.32.8', 'divine_council', 'sons of Israel', 'angels of God',
                '4QDeutj supports LXX', NULL, 'LXX original')""")
    db.execute("""INSERT INTO divergences
        (reference, category, mt_reading, lxx_reading, dss_witness, nt_follows, scholarly_consensus)
        VALUES ('PSA.22.16', 'christological', 'like a lion', 'they pierced',
                '5/6HevPs supports LXX', 'LXX', 'DSS supports verbal reading')""")
    db.execute("""INSERT INTO divergences
        (reference, category, mt_reading, lxx_reading, dss_witness, nt_follows)
        VALUES ('ISA.7.14', 'christological', 'young woman', 'virgin', NULL, 'LXX')""")
    db.commit()


def test_check_divergence_found(db):
    _seed_divergences(db)
    result = check_divergence("DEU.32.8", db)
    assert result is not None
    assert result["category"] == "divine_council"


def test_check_divergence_not_found(db):
    _seed_divergences(db)
    result = check_divergence("GEN.1.1", db)
    assert result is None


def test_get_divergences_all(db):
    _seed_divergences(db)
    results = get_divergences(db)
    assert len(results) == 3


def test_get_divergences_by_category(db):
    _seed_divergences(db)
    results = get_divergences(db, category="christological")
    assert len(results) == 2


def test_get_divergences_has_dss(db):
    _seed_divergences(db)
    results = get_divergences(db, has_dss=True)
    assert len(results) == 2  # DEU.32.8 and PSA.22.16 have DSS witness


def test_divergence_stats(db):
    _seed_divergences(db)
    stats = divergence_stats(db)
    assert stats["total"] == 3
    assert stats["by_category"]["divine_council"] == 1
    assert stats["by_category"]["christological"] == 2
    assert stats["with_dss"] == 2
    assert stats["nt_follows_lxx"] == 2
