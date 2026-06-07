#!/usr/bin/env python3
"""
Gera os arquivos de fixture para testes: PDFs mínimos válidos + TXTs correspondentes.
Os PDFs são gerados de forma determinística — mesmo conteúdo sempre produz mesmo MD5.

Uso:
    python scripts/generate_fixtures.py
    python scripts/generate_fixtures.py --output-dir tests/fixtures
"""

import argparse
import hashlib
import sys
from pathlib import Path

FIXTURES_DIR = Path(__file__).parent.parent / "tests" / "fixtures"

FIXTURES = {
    "nota_fiscal_sample": {
        "text": """\
NOTA FISCAL ELETRÔNICA - NF-e
Número: 000123456
Série: 001
Data de Emissão: 05/06/2026
Chave de Acesso: 3526 0212 3456 7800 0199 5500 1000 0123 4561 2345 6789 0

EMITENTE
Razão Social: Tech Solutions Ltda
CNPJ: 12.345.678/0001-99
IE: 123.456.789.012
Endereço: Rua das Flores, 100 - São Paulo/SP - CEP 01310-100

DESTINATÁRIO
Nome: João Silva
CPF: 123.456.789-00
Endereço: Av. Paulista, 1000 - São Paulo/SP - CEP 01310-200

PRODUTOS / SERVIÇOS
1. Serviço de Consultoria em TI
   Quantidade: 1 | Valor Unitário: R$ 2.500,00 | Total: R$ 2.500,00
2. Licença de Software Anual
   Quantidade: 1 | Valor Unitário: R$ 800,00 | Total: R$ 800,00

TOTAIS
Subtotal: R$ 3.300,00
PIS: R$ 21,45
COFINS: R$ 99,00
ISS: R$ 165,00
TOTAL DA NOTA: R$ 3.300,00

FORMA DE PAGAMENTO: PIX
INFORMAÇÕES COMPLEMENTARES: Prestação de serviços conforme contrato 2026/001
""",
    },
    "contrato_sample": {
        "text": """\
CONTRATO DE PRESTAÇÃO DE SERVIÇOS DE TECNOLOGIA

Contrato nº: 2026/001
Data de Assinatura: 01/06/2026

PARTES CONTRATANTES

CONTRATANTE:
Razão Social: Empresa Inovadora S.A.
CNPJ: 98.765.432/0001-10
Representante Legal: Maria Oliveira (Diretora Executiva)
Endereço: Av. Tecnologia, 500 - São Paulo/SP

CONTRATADA:
Razão Social: Tech Solutions Ltda
CNPJ: 12.345.678/0001-99
Representante Legal: Carlos Souza (CEO)
Endereço: Rua das Flores, 100 - São Paulo/SP

OBJETO DO CONTRATO
Cláusula 1ª - A CONTRATADA se compromete a prestar serviços de desenvolvimento
de software e consultoria em tecnologia da informação.

VALOR E FORMA DE PAGAMENTO
Cláusula 2ª - O valor total do contrato é de R$ 120.000,00 (cento e vinte mil reais),
a ser pago em 12 parcelas mensais de R$ 10.000,00.

VIGÊNCIA
Cláusula 3ª - O presente contrato tem vigência de 12 (doze) meses,
com início em 01/06/2026 e término em 31/05/2027, podendo ser renovado.

RESCISÃO
Cláusula 4ª - O contrato poderá ser rescindido por qualquer das partes
mediante aviso prévio de 30 (trinta) dias.

São Paulo, 01 de junho de 2026.

_______________________________    _______________________________
Maria Oliveira - CONTRATANTE        Carlos Souza - CONTRATADA
""",
    },
    "comprovante_pagamento_sample": {
        "text": """\
COMPROVANTE DE PAGAMENTO

Tipo: Transferência PIX
Status: APROVADO
Data e Hora: 05/06/2026 às 14:32:18

PAGADOR
Nome: João Silva
CPF: 123.456.789-00
Banco: Banco do Brasil
Agência: 1234 | Conta: 56789-0

BENEFICIÁRIO
Nome: Tech Solutions Ltda
CNPJ: 12.345.678/0001-99
Banco: Itaú Unibanco
Chave PIX: 12.345.678/0001-99 (CNPJ)

DETALHES DA TRANSAÇÃO
Valor: R$ 3.300,00
Descrição: Pagamento NF-e 000123456
ID da Transação: E00000000202606051432AB123456789
Código de Autenticação: 3A7F9E2B1C

Este comprovante é válido como documento fiscal nos termos da legislação vigente.
""",
    },
    "identidade_sample": {
        "text": """\
REPÚBLICA FEDERATIVA DO BRASIL
CARTEIRA DE IDENTIDADE

REGISTRO GERAL: 12.345.678-9
ÓRGÃO EXPEDIDOR: SSP/SP
DATA DE EXPEDIÇÃO: 15/03/2010

NOME: JOÃO DA SILVA
FILIAÇÃO:
  PAI: ANTÔNIO DA SILVA
  MÃE: MARIA DA SILVA

DATA DE NASCIMENTO: 20/08/1985
NATURALIDADE: SÃO PAULO/SP
CPF: 123.456.789-00

VÁLIDA EM TODO TERRITÓRIO NACIONAL

[DIGITAL DO POLEGAR DIREITO]
""",
    },
    "extrato_bancario_sample": {
        "text": """\
BANCO DO BRASIL S.A.
EXTRATO DE CONTA CORRENTE

Agência: 1234-5
Conta: 56.789-0
Titular: João Silva
CPF: 123.456.789-00
Período: 01/05/2026 a 31/05/2026

SALDO ANTERIOR: R$ 5.000,00

LANÇAMENTOS
Data       Histórico                           Valor        Saldo
01/05/2026 Saldo Anterior                                   R$ 5.000,00
05/05/2026 PIX Recebido - Empresa X            +R$ 8.500,00 R$ 13.500,00
10/05/2026 Débito Automático - Energia         -R$ 180,00   R$ 13.320,00
12/05/2026 TED Enviada - Tech Solutions Ltda   -R$ 3.300,00 R$ 10.020,00
15/05/2026 Tarifa Bancária                     -R$ 22,50    R$ 9.997,50
20/05/2026 PIX Recebido - Cliente B            +R$ 2.000,00 R$ 11.997,50
28/05/2026 Boleto Pago - Aluguel               -R$ 3.500,00 R$ 8.497,50
31/05/2026 IOF                                 -R$ 4,20     R$ 8.493,30

SALDO FINAL: R$ 8.493,30

Banco do Brasil - www.bb.com.br | SAC: 0800 729 0722
""",
    },
}


def create_minimal_pdf(title: str) -> bytes:
    """
    Cria um PDF mínimo válido com o título fornecido.
    Conteúdo determinístico — mesmo título sempre gera mesmo MD5.
    """
    try:
        from fpdf import FPDF
        from fpdf.enums import XPos, YPos
    except ImportError:
        raise ImportError(
            "fpdf2 é necessário para gerar fixtures. "
            "Instale com: pip install fpdf2  ou  make setup"
        ) from None
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.cell(0, 10, f"[Fixture: {title}]", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.cell(0, 10, "Documento de teste gerado automaticamente.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.cell(0, 10, f"Hash seed: ai-doc-classifier-{title}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    return pdf.output()



def generate(output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    for name, data in FIXTURES.items():
        txt_path = output_dir / f"{name}.txt"
        pdf_path = output_dir / f"{name}.pdf"

        txt_path.write_text(data["text"], encoding="utf-8")
        print(f"  Gerado: {txt_path.name}")

        pdf_bytes = create_minimal_pdf(name)
        pdf_path.write_bytes(pdf_bytes)
        md5 = hashlib.md5(pdf_bytes).hexdigest()
        print(f"  Gerado: {pdf_path.name} (MD5: {md5})")

    print(f"\nFixtures geradas em: {output_dir.resolve()}")
    print(f"Total: {len(FIXTURES)} pares PDF+TXT")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Gera fixtures de teste para o AI Document Classifier")
    parser.add_argument("--output-dir", default=str(FIXTURES_DIR), help="Diretório de saída")
    args = parser.parse_args()

    generate(Path(args.output_dir))
