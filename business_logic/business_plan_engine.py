from datetime import datetime
from business_logic.md_ad_matrix import md_ad_matrix


def get_current_md_antar(vimshottari_dasa: dict, target_date: str = None):

    if target_date:
        today = datetime.strptime(target_date, "%d-%m-%Y")
    else:
        today = datetime.today()

    for md_lord, md_data in vimshottari_dasa.items():

        md_start = datetime.strptime(md_data["start"], "%d-%m-%Y")
        md_end = datetime.strptime(md_data["end"], "%d-%m-%Y")

        if md_start <= today <= md_end:

            for bhukti_data in md_data["bhuktis"].values():

                for antar_lord, antar_data in bhukti_data["antars"].items():

                    antar_start = datetime.strptime(antar_data["start"], "%d-%m-%Y")
                    antar_end = datetime.strptime(antar_data["end"], "%d-%m-%Y")

                    if antar_start <= today <= antar_end:
                        return {
                            "mahadasha": md_lord,
                            "antar": antar_lord,
                            "start": antar_data["start"],
                            "end": antar_data["end"]
                        }

    return None


def generate_business_plan_from_dasha(current_dasha):

    md = current_dasha["mahadasha"]
    antar = current_dasha["antar"]
    start = current_dasha["start"]
    end = current_dasha["end"]

    primary_data = md_ad_matrix.get(md, {}).get(md)
    secondary_data = md_ad_matrix.get(md, {}).get(antar)

    primary_text = "-"
    secondary_text = "-"

    if primary_data:
        primary_text = f"{primary_data['narrative']} — {primary_data['focus']}"

    if md != antar and secondary_data:
        secondary_text = f"{secondary_data['narrative']} — {secondary_data['focus']}"

    return {
        "mahadasha": md,
        "antar": antar,
        "start_date": start,
        "end_date": end,
        "primary_focus": primary_text,
        "secondary_focus": secondary_text
    }




def get_md_bhukti_antar_range(vimshottari_dasa: dict,
                              from_date_str: str,
                              to_date_str: str):

    from_date = datetime.strptime(from_date_str, "%d-%m-%Y")
    to_date = datetime.strptime(to_date_str, "%d-%m-%Y")

    periods = []

    for md_lord, md_data in vimshottari_dasa.items():

        for bhukti_lord, bhukti_data in md_data["bhuktis"].items():

            for antar_lord, antar_data in bhukti_data["antars"].items():

                antar_start = datetime.strptime(antar_data["start"], "%d-%m-%Y")
                antar_end = datetime.strptime(antar_data["end"], "%d-%m-%Y")

                # Check overlap
                if antar_end >= from_date and antar_start <= to_date:

                    overlap_start = max(from_date, antar_start)
                    overlap_end = min(to_date, antar_end)

                    periods.append({
                        "from": overlap_start.strftime("%d-%m-%Y"),
                        "to": overlap_end.strftime("%d-%m-%Y"),
                        "mahadasha": md_lord,
                        "bhukti": bhukti_lord,
                        "antar": antar_lord
                    })

    return periods