import os

import pytest

from app.services.fiscal import FiscalQRParser, ParanaFiscalAdapter


PUBLIC_PR_QR = (
    "https://www.fazenda.pr.gov.br/nfce/qrcode"
    "?p=41240908403159000169650010000208571548369433%7C2%7C1%7C1%7C22B41AC94FACCFAD76931B4DD7A72CF312D73B26"
)


@pytest.mark.skipif(os.getenv("RUN_FISCAL_LIVE_TESTS") != "1", reason="consulta fiscal real e opt-in")
def test_pr_public_qr_adapter_contract():
    parsed = FiscalQRParser.parse(PUBLIC_PR_QR)
    result = ParanaFiscalAdapter().validate(parsed, PUBLIC_PR_QR)

    assert result.status == "authorized"
    assert result.issuer_cnpj == "08403159000169"
    assert result.total_amount_cents == 7165
    assert result.issued_at is not None
    assert result.consumer_cpf == "68145888972"
    assert result.http_status == 200
