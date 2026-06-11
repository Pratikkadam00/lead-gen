from __future__ import annotations

from app.services.decision_maker_extractor import extract_decision_maker_candidates


def test_press_page_extracts_chairman_quote():
    html = """
    <article>
      <p>Mohammed Alabbar, Chairman of Emaar Properties, said the new launch reflects strong buyer demand.</p>
    </article>
    """

    candidates = extract_decision_maker_candidates(html, "https://emaar.example/news/new-launch")

    assert candidates
    assert candidates[0].name == "Mohammed Alabbar"
    assert candidates[0].title == "Chairman"
    assert candidates[0].confidence == "high"
    assert "new launch" in candidates[0].evidence_snippet.lower()


def test_title_keyword_patterns_extract_common_executive_titles():
    html = """
    <p>Statement from Asha Mehta, CEO.</p>
    <p>Our Managing Director Rohan Kapoor announced the project.</p>
    <p>By Priya Shah, Marketing Director</p>
    """

    candidates = extract_decision_maker_candidates(html, "https://developer.example/press")
    names = {candidate.name: candidate.title for candidate in candidates}

    assert names["Asha Mehta"] == "CEO"
    assert names["Rohan Kapoor"] == "Managing Director"
    assert names["Priya Shah"] == "Marketing Director"


def test_repeated_medium_candidate_becomes_high_confidence():
    html = """
    <p>Priya Shah, Marketing Director, introduced the campaign.</p>
    <p>Priya Shah, Marketing Director, joined the leadership panel.</p>
    """

    candidates = extract_decision_maker_candidates(html, "https://developer.example/newsroom")

    assert candidates[0].name == "Priya Shah"
    assert candidates[0].mention_count >= 2
    assert candidates[0].confidence == "high"


def test_personal_linkedin_anchor_text_is_ignored():
    html = """
    <a href="https://www.linkedin.com/in/jane-founder">Jane Founder, CEO</a>
    <p>Company leadership details are available on request.</p>
    """

    candidates = extract_decision_maker_candidates(html, "https://developer.example/team")

    assert candidates == []


def test_department_navigation_phrases_are_not_decision_makers():
    html = """
    <p>Our Services Property Management, Partner, supports landlords across Dubai.</p>
    <p>Tech Human Resource Management, Partner, announced the hiring plan.</p>
    <p>Admin Finance Sales Support, CEO, joined the team page.</p>
    <p>Message From The, CEO, welcomes investors.</p>
    """

    candidates = extract_decision_maker_candidates(html, "https://brokerage.example/about")

    assert candidates == []


def test_junk_button_and_industry_text_is_rejected():
    html = """
    <p>Engineering Know More Rana, Director, appears near a website button.</p>
    <p>Read More Services Contact, CEO, appears in the navigation.</p>
    <p>Home About Menu, Founder, appears in the header.</p>
    """

    candidates = extract_decision_maker_candidates(html, "https://brokerage.example/team")

    assert candidates == []


def test_title_fragments_are_stripped_from_name_field():
    html = """
    <article>
      <p>Mr. Paul Palmer Chief, CEO, said the new platform would improve customer response speed.</p>
    </article>
    """

    candidates = extract_decision_maker_candidates(html, "https://developer.example/news")

    assert candidates
    assert candidates[0].name == "Paul Palmer"
    assert candidates[0].title == "CEO"
    assert "Chief" not in candidates[0].name


def test_clean_names_still_pass_after_junk_filter():
    html = """
    <p>Sandip Jaiswal, Sales Director, said the sales launch is active.</p>
    <p>Demitri Askinadze, Founder, announced the brokerage expansion.</p>
    """

    candidates = extract_decision_maker_candidates(html, "https://developer.example/press")
    names = {candidate.name: candidate.title for candidate in candidates}

    assert names["Sandip Jaiswal"] == "Sales Director"
    assert names["Demitri Askinadze"] == "Founder"


def test_page_furniture_names_are_dropped():
    html = """
    <p>Business Card Howard, CEO, appears near the contact section.</p>
    <p>Our Team Adrian, Founder, appears in a team grid heading.</p>
    <p>Head Office Michael, Managing Director, appears near office directions.</p>
    """

    candidates = extract_decision_maker_candidates(html, "https://agency.example/team")

    assert candidates == []


def test_initialism_and_common_noun_names_are_dropped():
    html = """
    <p>SG Strategy, Founder, announced the new property campaign.</p>
    <p>JP Office, CEO, appears in footer text.</p>
    <p>Business Group, Managing Director, appears in navigation copy.</p>
    """

    candidates = extract_decision_maker_candidates(html, "https://agency.example/news")

    assert candidates == []


def test_partial_chief_title_only_normalizes_to_ceo_with_context():
    no_context = extract_decision_maker_candidates(
        "<p>Asha Mehta, Chief, said the launch is live.</p>",
        "https://developer.example/press",
    )
    with_context = extract_decision_maker_candidates(
        "<p>Asha Mehta, Chief, said she serves as CEO for the group.</p>",
        "https://developer.example/press",
    )

    assert no_context[0].title == "Chief"
    assert with_context[0].title == "Chief Executive Officer"
