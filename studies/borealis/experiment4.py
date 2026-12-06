"""Experiment 4. Identify the edit and interpret both passages before deciding."""

import experiment3

FORMATS = {
    "evidence": (
        "Svar på fire korte linjer på bokmål. Bruk disse linjene i denne rekkefølgen:\n"
        "Endring: Siter akkurat det som er endret, fra original til ny ordlyd. "
        "Hvis bare formateringen er endret, beskriv endringen.\n"
        "Før: Forklar med egne ord hva det berørte utsagnet betydde før.\n"
        "Etter: Forklar med egne ord hva det berørte utsagnet betyr nå.\n"
        "Svar: Skriv bare én av de oppgitte etikettene etter «Svar:»."
    )
}


def inputs():
    return experiment3.inputs(FORMATS)


if __name__ == "__main__":
    experiment3.main(FORMATS, "evidence", __doc__)
