from supercut import lint, project, roadmap


def rules(doc, level=None, open_only=True):
    found = lint.lint(project.parse(doc))
    return [f.rule for f in found if (level is None or f.level == level) and (not open_only or f.open)]


def test_the_base_project_is_clean(doc):
    assert rules(doc) == []


def test_two_low_ends_block(doc):
    doc["placements"].append({"bus": "Bass", "source": "b", "stem": "Bass", "at": 9, "from": 9, "bars": 8})
    assert "low-end-clash" in rules(doc, "error")


def test_a_short_overlap_is_a_pickup_not_a_clash(doc):
    # b's vocal ends at 49 and a's starts there; a pickup a third of a bar early is fine
    doc["placements"][5]["at"] = 48.7
    doc["placements"][5]["from"] = 0.7
    assert "vocal-clash" not in rules(doc)


def test_two_hooks_block_even_when_filtered(doc):
    doc["placements"] += [
        {"bus": "Other", "source": "a", "stem": "Lead", "at": 33, "from": 33, "bars": 8},
        {"bus": "Other", "source": "b", "stem": "Bell", "at": 33, "from": 33, "bars": 8,
         "fx": [{"type": "highpass", "hz": 400}]},
    ]
    assert "hook-clash" in rules(doc, "error")


def test_collision_turns_clashes_into_warnings_a_why_answers(doc):
    doc["tone"] = "collision"
    doc["placements"].append({"bus": "Bass", "source": "b", "stem": "Bass", "at": 9, "from": 9, "bars": 8})
    assert rules(doc, "error") == []
    assert "low-end-clash" in rules(doc, "warning")
    doc["placements"][-1]["why"] = "the two 808s fighting is the joke"
    assert "low-end-clash" not in rules(doc)


def test_throws_and_backing_do_not_clash(doc):
    doc["placements"] += [
        {"bus": "Vocal Throws", "source": "a", "stem": "Vocals", "at": 20, "from": 20, "bars": 1},
        {"bus": "Backing", "source": "a", "stem": "Vocals", "at": 24, "from": 24, "bars": 4},
    ]
    assert "vocal-clash" not in rules(doc)


def test_a_layer_from_the_other_song_warns_unless_tucked(doc):
    layer = {"bus": "Drums", "source": "b", "stem": "Drums", "at": 17, "from": 17, "bars": 8}
    doc["placements"].append(layer)
    assert "layer" in rules(doc, "warning")
    layer["fx"] = [{"type": "highpass", "hz": 300}]
    layer["gain_db"] = -5
    assert "layer" not in rules(doc)


def test_ping_pong_vocals_warn(doc):
    doc["sections"][2:3] = [
        {"name": "Chorus 1a", "start": 33, "bars": 8, "vocal": "a", "instrumental": "a"},
        {"name": "Chorus 1b", "start": 41, "bars": 8, "vocal": "b", "instrumental": "a"},
    ]
    found = [f for f in lint.lint(project.parse(doc)) if f.rule == "short-block"]
    assert found and "8 bars" in found[0].message


def test_a_long_fakeout_warns(doc):
    doc["sections"][1]["vocal"] = "a"
    doc["placements"][2].update({"at": 33, "from": 33, "bars": 16})
    assert "fakeout" in rules(doc)
    # Not alone once the other song's drums come in under it, whatever the sections say
    doc["placements"].append({"bus": "Drums", "source": "b", "stem": "Drums", "at": 9, "from": 1, "bars": 24})
    assert "fakeout" not in rules(doc)


def test_a_section_naming_a_song_that_does_not_play_warns(doc):
    assert "absent" not in rules(doc)
    vocal = doc["placements"].pop()
    found = [f for f in lint.lint(project.parse(doc)) if f.rule == "absent"]
    assert [f.section for f in found] == ["Verse 2", "Outro"] and "a as its vocal" in found[0].message
    # Backing is still the song singing
    doc["placements"].append({**vocal, "bus": "Backing"})
    assert "absent" not in rules(doc)
    # A plan has nothing placed to hold it to
    doc["placements"] = []
    assert "absent" not in rules(doc)


def test_drums_in_a_section_with_no_instrumental_warn(doc):
    doc["sections"][0]["instrumental"] = None
    found = [f for f in lint.lint(project.parse(doc)) if f.rule == "owner" and f.section == "Intro"]
    assert any("groove from a" in f.message and "declares no instrumental" in f.message for f in found)


def test_a_block_is_filed_under_the_section_that_answers_it(doc):
    doc["sections"][2:3] = [
        {"name": "S1", "start": 33, "bars": 4, "vocal": "a", "instrumental": "a"},
        {"name": "S2", "start": 37, "bars": 4, "vocal": "a", "instrumental": "a", "why": "S2's reason"},
        {"name": "S3", "start": 41, "bars": 8, "vocal": "b", "instrumental": "a"},
    ]
    p = project.parse(doc)
    breaks = {r["section"]: r["breaks"] for r in roadmap.rows(p, lint.lint(p))}
    assert not any("S2's reason" in b for b in breaks["S1"])
    assert "short-block: S2's reason" in breaks["S2"]


def test_sections_must_not_leave_gaps(doc):
    doc["sections"][2]["start"] = 34
    assert "gap" in rules(doc, "error")


def test_no_sections_blocks(doc):
    doc["sections"] = []
    assert "no-roadmap" in rules(doc, "error")


def test_a_cameo_over_three_seconds_warns(doc):
    doc["songs"]["c"] = {"title": "Gamma", "cameo": True}
    doc["sources"]["c"] = {"folder": "stems/c", "stems": {"Vocals": "v.wav"}, "grid": {"bpm": 120, "beat_zero": 0}}
    cue = {"bus": "Other", "source": "c", "stem": "Vocals", "at": 30, "from": 1, "bars": 1}
    doc["placements"].append(cue)
    assert "cameo" not in rules(doc)
    cue["bars"] = 2
    assert "cameo" in rules(doc)


def test_runtime_outside_the_range_warns(doc):
    doc["bars"] = 120
    assert "runtime" in rules(doc)


def test_busy_bars_warn(doc):
    for n in range(8):
        doc["placements"].append({"bus": "Other", "source": "a", "stem": "Lead", "at": 17 + n * 0.5,
                                  "from": 17, "bars": 0.25})
    assert "busy" in rules(doc)


def test_one_hit_cut_from_several_stems_is_one_event(doc):
    for n in range(4):
        for stem in ("Drums", "Bass"):
            doc["placements"].append({"bus": "Drums", "source": "a", "stem": stem, "at": 17 + n,
                                      "from": 17, "bars": 0.25})
    assert "busy" not in rules(doc)


def test_answered_warnings_stay_in_the_report(doc):
    doc["sections"][1]["vocal"] = "a"
    doc["sections"][2]["vocal"] = "a"
    doc["placements"][2]["source"] = "a"
    doc["sections"][0]["why"] = "the reveal lands on the first drop"
    report = lint.report(lint.lint(project.parse(doc)))
    assert report["warnings"] == []
    assert report["answered"][0]["rule"] == "fakeout"


def _sampled_bass(doc, **pattern):
    doc["instruments"] = {"sub": {"source": "b", "stem": "Bass", "at_s": 0.5, "length_ms": 300},
                          "bell": {"source": "b", "stem": "Bell", "at_s": 0.5, "length_ms": 300},
                          "tap": {"source": "b", "stem": "Drums", "at_s": 0.5, "length_ms": 100}}
    doc["patterns"] = [{"bus": "Bass", "instrument": "sub", "at": 9, "bars": 1, "repeat": 4, "hits": [0], **pattern}]
    return doc


def test_a_sampled_bass_clashes_like_a_placed_one(doc):
    found = [f for f in lint.lint(project.parse(_sampled_bass(doc))) if f.rule == "low-end-clash"]
    assert found[0].level == "error" and "sub (sampled from b/Bass)" in found[0].message
    # Each part is named by its index in its own list
    assert found[0].to_dict()["placements"] == [1] and found[0].to_dict()["patterns"] == [0]
    # Under b's own instrumental it is b's bass, at home
    assert rules(_sampled_bass(doc, at=49)) == []


def test_a_sampled_layer_warns_unless_tucked_or_answered(doc):
    _sampled_bass(doc, bus="Drums", instrument="tap")
    assert "layer" in rules(doc, "warning")
    doc["patterns"][0]["why"] = "b's tap is the hook to come"
    assert "layer" not in rules(doc)
    del doc["patterns"][0]["why"]
    doc["instruments"]["tap"].update(fx=[{"type": "highpass", "hz": 300}], gain_db=-6)
    assert "layer" not in rules(doc)
    # One loud hit brings it back over
    doc["patterns"][0]["hits"] = [0, {"beat": 2, "gain_db": 6}]
    assert "layer" in rules(doc)


def test_a_syllable_made_elsewhere_is_its_songs_own_vocal(doc):
    doc["sources"]["syllables"] = {"song": "b", "folder": "samples", "stems": {"eh": "eh.wav"}, "roles": {"eh": "vocal"},
                                   "grid": {"bpm": 120.0, "beat_zero": 0.0}}
    doc["instruments"] = {"eh": {"source": "syllables", "stem": "eh", "at_s": 0, "length_ms": 300}}
    doc["patterns"] = [{"bus": "Vocals", "instrument": "eh", "at": 12, "bars": 1, "hits": [0], "after_windows": True}]
    doc["windows"] = [{"buses": "Vocals", "start": 12, "end": 12.25, "gain_db": -90}]
    assert rules(doc) == []
    # Said to be the other song's, it clashes with the lead
    doc["sources"]["syllables"]["song"] = "a"
    assert "vocal-clash" in rules(doc, "error")


def test_pickups_do_not_trigger_false_owner_or_unplanned_warnings(doc):
    # Vocal pickup 0.3 bars early into Chorus 1 (owned by b) should not flag owner
    doc["placements"][5]["at"] = 48.7
    doc["placements"][5]["from"] = 0.7
    assert rules(doc) == []
    # Pickup 0.3 bars before bar 1 should not trigger unplanned
    doc["placements"][0]["at"] = 0.7
    doc["placements"][0]["bars"] = 48.3
    assert "unplanned" not in rules(doc)


def test_long_placement_spanning_sections_is_checked_in_every_section(doc):
    # a's drums run straight from bar 1 across bar 49 into Verse 2 (which b owns)
    doc["placements"][0]["bars"] = 64
    found = [f for f in lint.lint(project.parse(doc)) if f.rule == "layer"]
    assert found and found[0].section == "Verse 2" and found[0].start == 49
    # Lead vocal placed inside Intro (which declares vocal: null) flags owner
    doc["placements"].append({"bus": "Vocals", "source": "a", "stem": "Vocals", "at": 1, "from": 1, "bars": 4})
    assert "owner" in rules(doc, "warning")


def test_third_song_can_be_answered_with_lint_why(doc):
    doc["songs"]["c"] = {"title": "Gamma"}
    assert "third-song" in rules(doc, "warning")
    doc["lint"] = {"third_song_why": "deliberate three-way mashup"}
    assert "third-song" not in rules(doc)


def test_busy_expands_repeats(doc):
    doc["placements"].append({"bus": "Other", "source": "a", "stem": "Lead", "at": 17, "from": 17,
                              "bars": 0.25, "repeat": 10})
    assert "busy" in rules(doc, "warning")


def test_hyperactivity_warnings_explain_why(doc):
    doc["sections"][2:3] = [
        {"name": "Chorus 1a", "start": 33, "bars": 8, "vocal": "a", "instrumental": "a"},
        {"name": "Chorus 1b", "start": 41, "bars": 8, "vocal": "b", "instrumental": "a"},
    ]
    doc["placements"].append({"bus": "Drums", "source": "b", "stem": "Drums", "at": 17, "from": 17, "bars": 8})
    doc["placements"].append({"bus": "Other", "source": "a", "stem": "Lead", "at": 17, "from": 17,
                              "bars": 0.25, "repeat": 10})
    findings = {f.rule: f.message for f in lint.lint(project.parse(doc))}
    for rule in ("short-block", "layer", "busy"):
        assert "hyperactive" in findings[rule].lower(), f"{rule}: {findings[rule]}"


def test_runtime_window_scales_from_source_lengths(doc, tmp_path):
    import json
    # Two long sources: 260 s and 320 s at 120 BPM (analysis JSONs, no audio files needed)
    for sid, dur in (("a", 260.0), ("b", 320.0)):
        ana = tmp_path / f"{sid}.analysis.json"
        ana.write_text(json.dumps({"schema": "pcmusic.analysis", "version": 2,
                                   "recording": {"file": f"{sid}.wav", "sha256": "0", "duration": dur},
                                   "grid": {"bpm": 120.0, "beat_zero": 0.0}}))
        doc["sources"][sid]["analysis"] = str(ana)
    # 140 bars at 120 BPM = 280 s (4:40): would fail hardcoded 2:30-3:30, passes scaled 2:30-5:20
    doc["bars"] = 140
    path = tmp_path / "project.json"
    project.save(str(path), doc)
    assert "runtime" not in [f.rule for f in lint.lint(project.load(str(path)))]
    # 180 bars = 360 s (6:00): still warns above 5:20 and notes it was scaled
    doc["bars"] = 180
    project.save(str(path), doc)
    rt = [f for f in lint.lint(project.load(str(path))) if f.rule == "runtime"]
    assert rt and "scaled from the sources" in rt[0].message


def test_layer_evaluates_gain_curve_within_the_overlap(doc):
    # Owner drums play at 0 dB in bars 1..16, then duck to -18 dB in bars 17..48
    doc["placements"][0]["gain_curve"] = {"steps": [[1, 0], [17, -18]]}
    # Guest drums at -5 dB in bars 17..25 are louder than the owner's -18 dB there, even though owner hit 0 dB earlier
    doc["placements"].append({"bus": "Drums", "source": "b", "stem": "Drums", "at": 17, "from": 17, "bars": 8,
                              "gain_db": -5, "fx": [{"type": "highpass", "hz": 300}]})
    assert "layer" in rules(doc, "warning")
