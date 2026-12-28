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
HISTORICAL = r"retraité(?:e)?|jusqu.au|jubilad[oa]|retirad[oa]|pensionat[oa]|gepensioneerd|aposentad[oa]|emerytowana|emerytowany|ehemalige[rsnm]?|fruhere[rsnm]?|frühere[rsnm]?|ausgeschieden|ehemals|ancien(?:ne)?s?|anciens collaborateurs|anteriores|exempleados|antigu[oa]s?|voormalig[e]?|precedenti|passati|passadas?|byli|były|była|alumni"
INACTIVE = r"stellenangebote|karriere|jobs?|careers?|references|références|referenzen|kundenstimmen|nos clients|testimonios|vacatures|offres d.emploi|recrutement|empleos|lavora con noi|vagas|oferty pracy"
HEADINGS = r"unser team|mitarbeiter|geschäftsführung|geschäftsleitung|notre équipe|l.équipe|nuestro equipo|ons team|il nostro team|nossa equipa|nasz zespół"
ROLE_PREFIX = (
    r"(?:senior |junior |lead |stellvertretende[r]? )?(?:softwareentwickler(?:in)?|entwickler(?:in)?|softwareingenieur(?:in)?|ingenieur(?:in)?|"
    r"geschäftsführer(?:in)?|geschäftsführung|geschäftsleitung|vorstand|gründer(?:in)?|mitgründer(?:in)?|"
    r"(?:team|vertriebs|abteilungs|bereichs|projekt|niederlassungs)?leiter(?:in)?|vertrieb(?:smitarbeiter(?:in)?)?|projektmanager(?:in)?|"
    r"ingénieur(?:e)?|développeu[rs](?:e)?|direct(?:eur|rice)|responsable|chef(?:fe)? de|fondat(?:eur|rice)|gérant(?:e)?|commercial(?:e)?|"
    r"ingenier[oa]|desarrollador(?:a)?|gerente|directora|jefe de|jefa de|fundador(?:a)?|ejecutiv[oa] de ventas|"
    r"ingegnere|sviluppat(?:ore|rice)|dirett(?:ore|rice)|responsabile|fondat(?:ore|rice)|"
    r"directeur|projectmanager|ontwikkelaar|softwareontwikkelaar|teamleider|verkoopmanager|oprichter|"
    r"engenheir[oa]|desenvolvedor(?:a)?|diretor(?:a)?|executiv[oa] de vendas|"
    r"inżynier|programista|programistka|kierownik|dyrektor|specjalista ds\. sprzedaży)\b"
)

CATEGORIES = {
    "sales": r"\b(?:sales|account (?:executive|manager)|business development|vertrieb\w*|commerciale?s?|ventes|ventas|vendas|vendite|vendita|verkoop\w*|sprzedazy)\b",
    "managers": r"\b(?:managers?|directors?|head of|team lead|\w*leiter(?:in)?|\w*manager(?:in)?|geschaftsfuhrer(?:in)?|geschaftsfuhrung|directeur|directrice|responsable|chef(?:fe)? de|gerente|directora|jef[ea]|direttore|direttrice|responsabile|teamleider|diretora?|kierownik|dyrektor)\b",
    "engineers": r"\b(?:engineers?|developer|\w*entwickler(?:in)?|\w*ingenieur(?:in|e)?|developpeur|developpeuse|ingenier[oa]|desarrollador(?:a)?|ingegnere|sviluppatore|sviluppatrice|\w*ontwikkelaar|engenheir[oa]|desenvolvedor(?:a)?|inzynier|programist(?:a|ka))\b",
}

# Only whole-title equivalents. Do not drop levels, departments or geography.
TITLES = {
    # ESCO preferred forms. Keep full occupational qualifiers.
    "ict project manager": (
        "ict project manager",
        "ict-projectmanager",
        "kierownik projektów w zakresie technologii informacyjno-telekomunikacyjnych",
    ),
    "ict system analyst": (
        "ict system analyst",
        "systeemanalist",
        "analityk systemów informacyjno-telekomunikacyjnych",
    ),
    "ict application developer": (
        "ict application developer",
        "twórca oprogramowania komputerowego technologii informacyjno-telekomunikacyjnych",
    ),
    "commercial sales representative": (
        "commercial sales representative",
        "commercieel vertegenwoordiger",
        "przedstawiciel handlowy",
    ),
    "data scientist": ("data scientist",),
    "data engineer": (
        "dateningenieur",
        "dateningenieurin",
        "ingénieur de données",
        "ingénieure de données",
        "ingeniero de datos",
        "ingeniera de datos",
        "ingegnere dei dati",
        "engenheiro de dados",
        "engenheira de dados",
        "inżynier danych",
    ),
    "sales manager": (
        "salesmanager",
        "kierownik ds. sprzedaży",
        "vertriebsmanager",
        "vertriebsmanagerin",
        "gerente de ventas",
        "gerente de vendas",
        "verkoopmanager",
        "kierownik sprzedaży",
    ),
    "sales representative": (
        "représentant des ventes",
        "représentante des ventes",
        "representante de ventas",
        "representante de vendas",
        "rappresentante di vendita",
    ),
    "product manager": (
        "chef de produit",
        "cheffe de produit",
        "kierownik ds. produktu",
        "produktmanager",
        "produktmanagerin",
        "productmanager",
        "gerente de producto",
        "gerente de produto",
    ),
    "marketing manager": (
        "gestor de marketing",
        "gestora de marketing",
        "kierownik ds. marketingu",
        "marketingmanager",
        "marketingmanagerin",
        "gerente de marketing",
    ),
    "software engineer": (
        "softwareingenieur",
        "softwareingenieurin",
        "ingénieur logiciel",
        "ingénieure logiciel",
        "ingeniero de software",
        "ingeniera de software",
        "ingegnere del software",
        "engenheiro de software",
        "engenheira de software",
        "inżynier oprogramowania",
    ),
    "software developer": (
        "développeur de logiciels",
        "développeuse de logiciels",
        "sviluppatore di software",
        "sviluppatrice di software",
        "software ontwikkelaar",
        "softwareentwickler",
        "softwareentwicklerin",
        "développeur logiciel",
        "développeuse logiciel",
        "desarrollador de software",
        "desarrolladora de software",
        "sviluppatore software",
        "sviluppatrice software",
        "softwareontwikkelaar",
        "desenvolvedor de software",
        "desenvolvedora de software",
    ),
    "project manager": (
        "gestor de proyectos",
        "gestora de proyectos",
        "chefe de projeto",
        "projektmanager",
        "projektmanagerin",
        "chef de projet",
        "cheffe de projet",
        "gerente de proyecto",
        "responsabile di progetto",
        "projectmanager",
        "gerente de projeto",
        "kierownik projektu",
    ),
    "sales director": (
        "directeur des ventes",
        "directrice des ventes",
        "director de ventas",
        "directora de ventas",
        "direttore vendite",
        "direttrice vendite",
        "diretor de vendas",
        "diretora de vendas",
        "dyrektor sprzedaży",
    ),
    "team lead": ("teamleiter", "teamleiterin", "teamleider", "kierownik zespołu"),
}
TRANSLATIONS = {
    word: canonical for canonical, words in TITLES.items() for word in words
}


def translation(value):
    """A slash may join two whole dictionary labels for a single occupation."""
    parts = value.split("/")
    if len(parts) == 1:
        return TRANSLATIONS.get(value)
    if len(parts) == 2:
        left, right = (TRANSLATIONS.get(part.strip()) for part in parts)
        if left and left == right:
            return left
    return None


PROFILE_PREFIX = re.compile(
    r"^(?:view profile|profile|profil(?: ansehen)?|voir le profil|ver perfil|perfil|"
    r"vedi profilo|profilo|bekijk profiel|profiel|zobacz profil)\s*[:–—-]\s*",
    re.IGNORECASE,
)
TITLE_PREFIX = re.compile(
    r"^(?:job title|role|position|funktion|poste|fonction|cargo|puesto|ruolo|"
    r"functie|função|stanowisko)\s*:\s*",
    re.IGNORECASE,
)
