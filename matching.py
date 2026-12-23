# Helper that safely converts any value (including None) into a trimmed,
# lowercase string so comparisons like niche and region checks never crash
# or fail because of accidental uppercase letters or extra spaces.
def _clean_text(value):
    if value is None:
        return ""
    return str(value).strip().lower()


# Helper that safely reads a field from either a Python dict or a sqlite3.Row
# object, returning a default value when the key is missing or None.
def _get_field(record, key, default=None):
    if record is None:
        return default
    if isinstance(record, dict):
        value = record.get(key, default)
    else:
        value = record[key] if key in record.keys() else default
    return default if value is None else value


# Pure, deterministic rule-based matcher that scores how well a creator fits a
# brand campaign on a 0-100 scale. It checks four transparent signals: niche,
# follower range, budget vs. rate overlap, and audience region, returning the
# numeric score, a readable label, and short reasons for the UI breakdown.
def get_fit_label(creator_profile, campaign):
    if not creator_profile or not campaign:
        return {
            "score": 0,
            "label": "Low Fit",
            "reasons": ["Complete your creator profile to calculate fit."],
        }

    score = 0
    reasons = []

    # 1. Niche match (up to 35 points)
    creator_niche = _clean_text(_get_field(creator_profile, "niche", ""))
    creator_sub_niche = _clean_text(_get_field(creator_profile, "sub_niche", ""))
    campaign_niche = _clean_text(_get_field(campaign, "niche", ""))

    if creator_niche and campaign_niche and creator_niche == campaign_niche:
        score += 35
        reasons.append("Exact niche match (+35)")
    elif campaign_niche and (
        (creator_sub_niche and campaign_niche in creator_sub_niche)
        or (creator_niche and creator_niche in campaign_niche)
        or (creator_niche and campaign_niche in creator_niche)
    ):
        score += 20
        reasons.append("Related niche or sub-niche overlap (+20)")
    else:
        # Check for any shared word (for example: "Personal Finance" vs "Finance")
        creator_words = set((creator_niche + " " + creator_sub_niche).split())
        campaign_words = set(campaign_niche.split())
        if creator_words.intersection(campaign_words):
            score += 20
            reasons.append("Shared niche keyword (+20)")
        else:
            reasons.append("Different niche (+0)")

    # 2. Follower range match (up to 25 points)
    followers = int(_get_field(creator_profile, "followers", 0))
    min_followers = int(_get_field(campaign, "min_followers", 0))
    max_followers = int(_get_field(campaign, "max_followers", 0))

    if min_followers <= followers <= max_followers:
        score += 25
        reasons.append("Followers inside target range (+25)")
    else:
        lower_buffer = int(min_followers * 0.75)
        upper_buffer = int(max_followers * 1.25)
        if lower_buffer <= followers <= upper_buffer:
            score += 12
            reasons.append("Followers close to target range (+12)")
        else:
            reasons.append("Followers outside target range (+0)")

    # 3. Budget vs. creator rate overlap (up to 25 points)
    budget = int(_get_field(campaign, "budget", 0))
    rate_min = int(_get_field(creator_profile, "rate_min", 0))
    rate_max = int(_get_field(creator_profile, "rate_max", 0))

    if budget >= rate_min and budget <= rate_max:
        score += 25
        reasons.append("Budget fits within your rate range (+25)")
    elif budget > rate_max and rate_max >= 0:
        score += 25
        reasons.append("Budget covers your maximum rate (+25)")
    elif rate_min > 0 and budget >= int(rate_min * 0.8):
        score += 12
        reasons.append("Budget is close to your minimum rate (+12)")
    else:
        reasons.append("Budget is below your minimum rate (+0)")

    # 4. Audience region match (up to 15 points)
    creator_region = _clean_text(_get_field(creator_profile, "audience_region", ""))
    target_region = _clean_text(_get_field(campaign, "target_region", ""))

    if target_region == "global" or creator_region == "global":
        score += 15
        reasons.append("Global audience region match (+15)")
    elif creator_region and target_region and creator_region == target_region:
        score += 15
        reasons.append("Exact audience region match (+15)")
    elif creator_region and target_region and (
        creator_region in target_region or target_region in creator_region
    ):
        score += 8
        reasons.append("Partial audience region match (+8)")
    else:
        reasons.append("Different audience region (+0)")

    # Keep the score strictly between 0 and 100.
    if score < 0:
        score = 0
    elif score > 100:
        score = 100

    # Convert numeric score into a plain-English fit label.
    if score >= 75:
        label = "Strong Fit"
    elif score >= 45:
        label = "Partial Fit"
    else:
        label = "Low Fit"

    return {
        "score": score,
        "label": label,
        "reasons": reasons,
    }
