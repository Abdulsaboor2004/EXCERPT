"""Deterministic navigation and job-title vocabulary. Preserve the publisher's text."""

import re
import unicodedata


def fold(text):
    value = unicodedata.normalize("NFKD", text.casefold().replace("ł", "l"))
    return " ".join(
        re.findall(
            r"[a-z0-9]+", "".join(ch for ch in value if not unicodedata.combining(ch))
        )
    )


TEAM = re.compile(
    r"(?:(?:meet|discover) )?(?:(?:our|the) )?(?:team|people|staff|leadership|management|executives|leadership team|management team|executive team|professionals|experts|team members)|"
    r"unser(?:e)? (?:team|mitarbeiter|experten)|unser team kennenlernen|geschaftsfuhrung|mitarbeiter|mitarbeitende|geschaftsleitung|vorstand|wer wir sind team|"
    r"(?:(?:l|notre|les) )?(?:equipe|equipe dirigeante|collaborateurs|direction|comite de direction)|"
    r"(?:(?:el|nuestro) )?(?:equipo|equipo directivo)|ons team|onze mensen|medewerkers|directie|"
    r"il nostro team|la squadra|le persone|persone|a nossa equipa|nossa equipe|equipa|equipe|nasz zespol|zespol|zarzad"
)
ABOUT = {
    "about",
    "about us",
    "company",
    "our company",
    "who we are",
    "about the company",
    "uber uns",
    "ueber uns",
    "unternehmen",
    "unser unternehmen",
    "wir uber uns",
    "wer wir sind",
    "firma",
    "a propos",
    "a propos de nous",
    "qui sommes nous",
    "entreprise",
    "societe",
    "sobre nosotros",
    "quienes somos",
    "empresa",
    "chi siamo",
    "azienda",
    "over ons",
    "wie zijn wij",
    "over",
    "sobre nos",
    "quem somos",
    "o nas",
    "kim jestesmy",
}
HISTORICAL = r"ehemalige[rsnm]?|fruhere[rsnm]?|frühere[rsnm]?|ausgeschieden|ehemals|ancien(?:ne)?s?|anciens collaborateurs|anteriores|exempleados|antigu[oa]s?|voormalig[e]?|precedenti|passati|passadas?|byli|były|była|alumni"
INACTIVE = r"stellenangebote|karriere|jobs?|careers?|references|références|referenzen|kundenstimmen|nos clients|testimonios|vacatures|offres d.emploi|recrutement|empleos|lavora con noi|vagas|oferty pracy"
HEADINGS = r"unser team|mitarbeiter|geschäftsführung|geschäftsleitung|notre équipe|l.équipe|nuestro equipo|ons team|il nostro team|nossa equipa|nasz zespół"
ROLE_PREFIX = (
    r"(?:senior |junior |lead |stellvertretende[r]? )?(?:softwareentwickler(?:in)?|entwickler(?:in)?|softwareingenieur(?:in)?|ingenieur(?:in)?|"
    r"geschäftsführer(?:in)?|geschäftsleitung|vorstand|gründer(?:in)?|mitgründer(?:in)?|"
    r"(?:team|vertriebs|abteilungs|bereichs|projekt|niederlassungs)?leiter(?:in)?|vertrieb(?:smitarbeiter(?:in)?)?|projektmanager(?:in)?|"
    r"ingénieur(?:e)?|développeu[rs](?:e)?|direct(?:eur|rice)|responsable|chef(?:fe)? de|fondat(?:eur|rice)|gérant(?:e)?|commercial(?:e)?|"
    r"ingenier[oa]|desarrollador(?:a)?|gerente|directora|jefe de|jefa de|fundador(?:a)?|ejecutiv[oa] de ventas|"
    r"ingegnere|sviluppat(?:ore|rice)|dirett(?:ore|rice)|responsabile|fondat(?:ore|rice)|"
    r"directeur|ontwikkelaar|softwareontwikkelaar|teamleider|verkoopmanager|oprichter|"
    r"engenheir[oa]|desenvolvedor(?:a)?|diretor(?:a)?|executiv[oa] de vendas|"
    r"inżynier|programista|programistka|kierownik|dyrektor|specjalista ds\. sprzedaży)\b"
)

CATEGORIES = {
    "sales": r"\b(?:sales|account (?:executive|manager)|business development|vertrieb\w*|commerciale?s?|ventes|ventas|vendas|vendite|verkoop\w*|sprzedazy)\b",
    "managers": r"\b(?:managers?|directors?|head of|team lead|\w*leiter(?:in)?|\w*manager(?:in)?|geschaftsfuhrer(?:in)?|directeur|directrice|responsable|chef(?:fe)? de|gerente|directora|jef[ea]|direttore|direttrice|responsabile|teamleider|diretora?|kierownik|dyrektor)\b",
    "engineers": r"\b(?:engineers?|developer|\w*entwickler(?:in)?|\w*ingenieur(?:in|e)?|developpeur|developpeuse|ingenier[oa]|desarrollador(?:a)?|ingegnere|sviluppatore|sviluppatrice|\w*ontwikkelaar|engenheir[oa]|desenvolvedor(?:a)?|inzynier|programist(?:a|ka))\b",
}
