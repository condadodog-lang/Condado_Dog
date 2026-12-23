import streamlit as st
import pandas as pd
from datetime import datetime, time, timedelta
import math
from decimal import Decimal, ROUND_HALF_UP
import gspread
from google.oauth2.service_account import Credentials
from fpdf import FPDF
from io import BytesIO
import os
import pytz # Biblioteca para lidar com fuso-horário

# --- CONFIGURAÇÃO DA PÁGINA E ESTILO CSS ---
st.set_page_config(
    page_title="Orçamento Condado Dog",
    page_icon="🐾",
    layout="centered"
)

# CSS com Media Query para responsividade
st.markdown("""
<style>
    :root {
        --primary-color: #F37F21; --secondary-color: #2A3A60; --background-color: #F0F2F6;
        --text-color: #333333; --widget-background: #FFFFFF; --green-color: #28a745;
    }
    .main { background-color: var(--background-color); }
    .block-container { padding-top: 4rem; padding-bottom: 3rem; padding-left: 2rem; padding-right: 2rem; }
    h1, h2, h3 { color: var(--secondary-color); font-weight: bold; text-align: center; }
    h1 { white-space: nowrap; }
    .subtitle { text-align: center; color: #555; font-size: 1.1em; margin-bottom: 1.5rem; }
    div[data-testid="stImage"] { text-align: center; }
    .stButton>button {
        background-color: var(--primary-color); color: white; border-radius: 8px; height: 3em;
        width: 100%; border: none; font-weight: bold; transition: all 0.2s ease-in-out;
    }
    .stButton>button:hover { background-color: #d86d1a; box-shadow: 0px 4px 15px rgba(0,0,0,0.1); }
    .results-grid {
        display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; margin-bottom: 1rem;
    }
    .metric-box {
        background-color: var(--widget-background); border: 1px solid #E0E0E0; border-radius: 8px;
        padding: 20px; display: flex; flex-direction: column; justify-content: center;
        align-items: center; height: 120px; box-shadow: 0px 4px 15px rgba(0,0,0,0.05);
    }
    .metric-label { font-size: 16px; color: #555; margin-bottom: 8px; text-align: center; }
    .metric-value { font-size: 28px; font-weight: bold; color: var(--secondary-color); }
    .metric-value.green { color: var(--green-color); }
    .final-value-box {
        background-color: #e6f7ff; border: 2px solid #a8dadc; padding: 20px;
        border-radius: 8px; text-align: center;
    }
    .final-value-box .metric-label { font-size: 18px; }
    .final-value-box .metric-value { font-size: 36px; color: var(--primary-color); }
    .stAlert { border-radius: 8px; }

    @media (max-width: 700px) {
        .results-grid {
            grid-template-columns: 1fr;
        }
        .metric-label { font-size: 15px; }
    }
</style>
""", unsafe_allow_html=True)


# --- CONEXÃO COM GOOGLE SHEETS ---
@st.cache_resource(ttl=600)
def get_gsheet_client():
    scopes = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
    creds = Credentials.from_service_account_info(st.secrets["gcp_service_account"], scopes=scopes)
    return gspread.authorize(creds)

@st.cache_data(ttl=600)
def fetch_all_data_from_gsheet():
    try:
        client = get_gsheet_client()
        spreadsheet = client.open("Condado Dog")
        
        worksheet_diaria = spreadsheet.worksheet("Diária")
        df_diaria = pd.DataFrame(worksheet_diaria.get_all_records())
        cols_to_numeric_diaria = ['Quantidade de Diárias', 'Valor da Diária', 'Alta temporada']
        for col in cols_to_numeric_diaria:
            df_diaria[col] = pd.to_numeric(df_diaria[col], errors='coerce')
        df_diaria.dropna(subset=cols_to_numeric_diaria, inplace=True)

        worksheet_mensal = spreadsheet.worksheet("Mensal")
        df_mensal = pd.DataFrame(worksheet_mensal.get_all_records())
        cols_to_numeric_mensal = ['Vezes por semana', 'Valor']
        for col in cols_to_numeric_mensal:
            df_mensal[col] = pd.to_numeric(df_mensal[col], errors='coerce')
        
        worksheet_fidelidade = spreadsheet.worksheet("Mensal Fidelidade")
        df_fidelidade = pd.DataFrame(worksheet_fidelidade.get_all_records())
        cols_to_numeric_fidelidade = ['Vezes por semana', 'Valor']
        for col in cols_to_numeric_fidelidade:
            df_fidelidade[col] = pd.to_numeric(df_fidelidade[col], errors='coerce')
        
        return df_diaria, df_mensal, df_fidelidade
    except Exception as e:
        st.error(f"Erro ao conectar com o Google Sheets: {e}")
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

def salvar_orcamento_gsheet(dados_orcamento):
    try:
        client = get_gsheet_client()
        spreadsheet = client.open("Condado Dog")
        worksheet = spreadsheet.worksheet("Registro de Orçamentos")
        dados_formatados = [str(dado) for dado in dados_orcamento]
        worksheet.append_row(dados_formatados, value_input_option='USER_ENTERED')
        st.info("✅ Orçamento registrado com sucesso no histórico!")
    except Exception as e:
        st.error(f"Não foi possível salvar o orçamento na planilha. Verifique se a aba 'Registro de Orçamentos' existe.")
        st.error(f"Detalhe do erro: {e}")


# --- LÓGICAS DE CÁLCULO ---

def calcular_diarias_por_janela(entrada_dt, saida_dt):
    """Diária de referência das 07h às 07h, com cobrança pela janela de saída."""
    if saida_dt <= entrada_dt:
        return 0.0

    # O check-in inicia a diária do próprio dia, independentemente do
    # horário de entrada dentro das janelas de funcionamento.
    dias_inteiros = (saida_dt.date() - entrada_dt.date()).days
    horario_saida = saida_dt.time()

    # Domingos têm apenas a janela de saída de 13h a 14h, com meia diária.
    # A data de domingo recebe sempre o acréscimo de meia diária; horários
    # fora da janela devem ser conferidos pelo atendente.
    if saida_dt.weekday() == 6:
        adicional = 0.5
    elif horario_saida <= time(9, 0):
        adicional = 0.0
    elif horario_saida <= time(14, 0):
        adicional = 0.5
    else:
        adicional = 1.0

    # Preserve a cobrança mínima de uma diária para hospedagem no mesmo dia.
    return max(1.0, dias_inteiros + adicional)

TARIFA_ULTIMAS_VAGAS = 150.0


def arredondar_moeda(valor):
    return float(Decimal(str(valor)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def formatar_moeda(valor):
    return "R$ " + f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def formatar_percentual(valor):
    return f"{valor:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "%"


def calcular_orcamento_base(df, num_caes, entrada_dt, saida_dt, alta_temporada, ultimas_vagas=False):
    if num_caes <= 0 or (df.empty and not ultimas_vagas):
        return None, None, None
    if saida_dt <= entrada_dt:
        st.warning("A data e hora de saída devem ser posteriores à data e hora de entrada.")
        return None, None, None

    qtd_diarias_cobradas = calcular_diarias_por_janela(entrada_dt, saida_dt)

    # As três modalidades usam uma tarifa fixa por cão, sem escala por duração.
    if ultimas_vagas:
        valor_diaria = TARIFA_ULTIMAS_VAGAS
    else:
        coluna_preco = 'Alta temporada' if alta_temporada else 'Valor da Diária'
        preco_row_base = df[df['Quantidade de Diárias'] == 1]
        if preco_row_base.empty:
            st.error("Cadastre a tarifa de uma diária na planilha Diária.")
            return None, None, None
        valor_diaria = float(preco_row_base.iloc[0][coluna_preco])
        if not math.isfinite(valor_diaria) or valor_diaria <= 0:
            st.error("A tarifa de uma diária precisa ser um valor positivo.")
            return None, None, None

    # A mesma tarifa se aplica às frações cobradas; não há desconto progressivo.
    valor_total = arredondar_moeda(
        Decimal(str(qtd_diarias_cobradas)) * Decimal(str(valor_diaria)) * num_caes
    )
    return qtd_diarias_cobradas, valor_diaria, valor_total


def calcular_descontos_finais(valor_bruto, desconto_daycare, percentual):
    # Desconto comercial incide apenas sobre o saldo após o abatimento da creche.
    if not math.isfinite(percentual) or percentual < 0 or percentual > 100:
        raise ValueError("O desconto negociado deve estar entre 0% e 100%.")
    desconto_daycare = arredondar_moeda(max(0.0, min(desconto_daycare, valor_bruto)))
    subtotal = arredondar_moeda(Decimal(str(valor_bruto)) - Decimal(str(desconto_daycare)))
    desconto_negociado = arredondar_moeda(
        Decimal(str(subtotal)) * Decimal(str(percentual)) / Decimal("100")
    )
    valor_final = arredondar_moeda(Decimal(str(subtotal)) - Decimal(str(desconto_negociado)))
    return desconto_daycare, subtotal, desconto_negociado, valor_final


def valor_mensal_padrao(df_plano, frequencia, num_caes):
    """Valor do plano correspondente à frequência semanal, para todos os cães."""
    if df_plano.empty or frequencia < 1:
        return 0.0
    plano = df_plano[df_plano["Vezes por semana"] == frequencia]
    if plano.empty or pd.isna(plano.iloc[0]["Valor"]):
        return 0.0
    valor = float(plano.iloc[0]["Valor"])
    if not math.isfinite(valor) or valor <= 0:
        return 0.0
    return arredondar_moeda(Decimal(str(valor)) * num_caes)


def calcular_desconto_daycare(entrada_dt, saida_dt, dias_plano_daycare, valor_mensal_total, valor_bruto):
    """Abatimento da creche para mensalistas e fidelizados, em todas as temporadas."""
    if not dias_plano_daycare or valor_mensal_total <= 0 or valor_bruto <= 0:
        return 0.0, 0
    dias_plano = set(dias_plano_daycare)
    dias_coincidentes = 0
    data_atual = entrada_dt.date()
    while data_atual <= saida_dt.date():
        if data_atual.weekday() in dias_plano:
            dias_coincidentes += 1
        data_atual += timedelta(days=1)
    # Base de quatro semanas, igual à versão usada em produção.
    # O abatimento não excede a mensalidade informada nem o valor bruto do hotel.
    desconto = Decimal(str(valor_mensal_total)) * dias_coincidentes / (4 * len(dias_plano))
    return arredondar_moeda(min(desconto, Decimal(str(valor_mensal_total)), Decimal(str(valor_bruto)))), dias_coincidentes


def formatar_diarias_fracao(dias):
    inteiro = int(dias)
    fracao_decimal = dias - inteiro
    fracao_map = {0.25: "¹⁄₄", 0.5: "¹⁄₂", 0.75: "³⁄₄"}
    if inteiro == 0 and fracao_decimal in fracao_map: return fracao_map[fracao_decimal]
    if fracao_decimal == 0: return str(inteiro)
    if fracao_decimal in fracao_map: return f"{inteiro}{fracao_map[fracao_decimal]}"
    return f"{dias:.2f}".replace('.',',')


# --- FUNÇÕES DE GERAÇÃO DE PDF ---
class PropostaPDF(FPDF):
    """Aplique a identidade visual e respeite a área útil em todas as páginas."""

    def __init__(self, data_orcamento):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.data_orcamento = data_orcamento
        self.fonte_proposta = "Arial"
        self.tem_fundo = os.path.exists("fundo_relatorio.png")
        self.set_margins(left=20, top=72, right=20)
        # O rodapé da arte é alto: não permita texto abaixo de ~232 mm.
        self.set_auto_page_break(auto=True, margin=65)
        if os.path.exists("DejaVuSans.ttf") and os.path.exists("DejaVuSans-Bold.ttf"):
            self.add_font("DejaVu", "", "DejaVuSans.ttf")
            self.add_font("DejaVu", "B", "DejaVuSans-Bold.ttf")
            self.fonte_proposta = "DejaVu"

    def header(self):
        # Repita a arte original, com seu cabeçalho e rodapé, inclusive nas continuações.
        if self.tem_fundo:
            self.image("fundo_relatorio.png", x=0, y=0, w=self.w, h=self.h)
        self.set_y(52)
        self.set_x(self.l_margin)
        self.set_font(self.fonte_proposta, "B", 13)
        self.set_text_color(255, 255, 255) if self.tem_fundo else self.set_text_color(42, 58, 96)
        self.cell(0, 10, f"Data: {self.data_orcamento}", align="R",
                  new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)
        self.set_y(72)
        self.set_x(self.l_margin)
        if self.page_no() > 1:
            self.set_font(self.fonte_proposta, "B", 10.5)
            self.cell(0, 6, "Continuação do orçamento", new_x="LMARGIN", new_y="NEXT")
            self.ln(2)


def preparar_proposta_pdf(data_orcamento=""):
    pdf = PropostaPDF(data_orcamento)
    pdf.add_page()
    return pdf, pdf.fonte_proposta


def gerar_proposta_pdf(dados):
    pdf, font_family = preparar_proposta_pdf(dados.get("data_orcamento", ""))

    def add_info_line(label, value, destaque=False):
        # Reserva espaço para o rótulo e permite quebra de linha no valor.
        altura = 6
        if pdf.will_page_break(altura):
            pdf.add_page()
        pdf.set_x(pdf.l_margin)
        pdf.set_font(font_family, "B", 10.8)
        pdf.cell(55, altura, label, new_x="RIGHT", new_y="TOP")
        pdf.set_font(font_family, "B" if destaque else "", 10.8)
        pdf.multi_cell(0, altura, str(value), new_x="LMARGIN", new_y="NEXT")

    add_info_line("Tutor(a):", dados["nome_dono"])
    add_info_line("Dog(s):", dados["nomes_caes"])
    add_info_line("Check-in:", f"{dados['data_entrada']} às {dados['horario_entrada'].replace(':', 'H')}")
    add_info_line("Check-out:", f"{dados['data_saida']} às {dados['horario_saida'].replace(':', 'H')}")
    add_info_line("Diárias:", str(dados["diarias_cobradas"]))
    add_info_line("Preço Diária:", formatar_moeda(dados["valor_diaria"]))
    add_info_line("Modalidade:", dados["modalidade"].replace("–", "-"))
    if dados.get("desconto", 0) > 0 or dados.get("desconto_negociado", 0) > 0:
        add_info_line("Subtotal Hotel:", formatar_moeda(dados["valor_bruto"]))
        if dados.get("desconto", 0) > 0:
            add_info_line("Desconto Daycare:", "- " + formatar_moeda(dados["desconto"]))
        if dados.get("desconto_negociado", 0) > 0:
            add_info_line("Desconto comercial:", formatar_percentual(dados["percentual_desconto"]) + " (- " + formatar_moeda(dados["desconto_negociado"]) + ")")
    add_info_line("Valor Total:", formatar_moeda(dados["valor_final"]), destaque=True)

    observacao = str(dados.get("observacao") or "").strip()
    if observacao:
        # Não deixe o título isolado no fim de uma página.
        if pdf.will_page_break(4 + 6 + 4.6):
            pdf.add_page()
        pdf.ln(4)
        pdf.set_x(pdf.l_margin)
        pdf.set_font(font_family, "B", 10.8)
        pdf.cell(0, 6, "Observações:", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font(font_family, "", 10.5)
        # Quebra linhas automaticamente; toda página continua dentro das margens.
        pdf.multi_cell(0, 4.6, observacao, new_x="LMARGIN", new_y="NEXT")

    buffer = BytesIO()
    pdf.output(buffer)
    return buffer.getvalue()


# --- INTERFACE DO USUÁRIO (STREAMLIT) ---
df_precos, df_mensal, df_fidelidade = fetch_all_data_from_gsheet()

col1, col2, col3 = st.columns([1, 2, 1])
with col2:
    if os.path.exists("logo.png"):
        st.image("logo.png")
st.title("Calculadora de Orçamento", anchor=False)
st.markdown("<p class='subtitle'>Ferramenta interna para simulação de orçamento de hospedagem.</p>", unsafe_allow_html=True)
st.markdown("---")

with st.container(border=True):
    st.subheader("🐾 Dados do Responsável e dos Pets")
    nome_dono = st.text_input("Nome do Responsável")
    if 'num_caes' not in st.session_state:
        st.session_state.num_caes = 1
    st.session_state.num_caes = st.number_input(
        "Quantidade de Cães", min_value=1, value=st.session_state.num_caes, step=1, key="num_caes_selector"
    )
    st.markdown("---")
    tipo_cliente = st.radio(
        "Tipo de Cliente",
        ["Cliente Avulso", "Cliente Mensal", "Cliente Mensal Fidelizado"],
        horizontal=True, key="tipo_cliente"
    )
    dias_plano_daycare = []
    if st.session_state.tipo_cliente != "Cliente Avulso":
        st.markdown("Marque os dias da semana do plano Daycare:")
        dias_semana_cols = st.columns(5)
        dias_map = {"Segunda": 0, "Terça": 1, "Quarta": 2, "Quinta": 3, "Sexta": 4}
        for i, (dia, valor) in enumerate(dias_map.items()):
            if dias_semana_cols[i].checkbox(dia, key=f"dia_{dia}"):
                dias_plano_daycare.append(valor)
    modalidade = st.radio(
        "Modalidade de hospedagem",
        ["Temporada normal", "Alta temporada", "Alta temporada – últimas vagas"],
        key="modalidade_hospedagem"
    )
    alta_temporada = modalidade == "Alta temporada"
    ultimas_vagas = modalidade == "Alta temporada – últimas vagas"
    valor_pago_mensal = 0.0
    cliente_daycare = tipo_cliente in ("Cliente Mensal", "Cliente Mensal Fidelizado")
    if ultimas_vagas:
        st.info("R$ 150,00 por diária, por cão, sem desconto progressivo.")
    if cliente_daycare and dias_plano_daycare:
        df_plano = df_fidelidade if tipo_cliente == "Cliente Mensal Fidelizado" else df_mensal
        frequencia_plano = len(dias_plano_daycare)
        valor_padrao = valor_mensal_padrao(df_plano, frequencia_plano, st.session_state.num_caes)

        # Reinicie o ajuste comercial da mensalidade ao trocar o tutor, o
        # tipo de cliente, os dias do plano, a quantidade de cães ou a tabela.
        contexto_plano = (
            nome_dono.strip(), tipo_cliente, tuple(dias_plano_daycare),
            st.session_state.num_caes, valor_padrao
        )
        if st.session_state.get("contexto_plano_daycare") != contexto_plano:
            st.session_state["contexto_plano_daycare"] = contexto_plano
            st.session_state["versao_plano_daycare"] = st.session_state.get("versao_plano_daycare", 0) + 1
        versao_plano = st.session_state["versao_plano_daycare"]

        if valor_padrao > 0:
            st.caption(
                f"Plano automático: {frequencia_plano}x por semana — "
                f"{formatar_moeda(valor_padrao)} por mês (total dos cães)."
            )
        else:
            st.warning("Valor do plano não encontrado na tabela de preços. Verifique a planilha ou informe a mensalidade personalizada.")

        usar_mensalidade_personalizada = st.checkbox(
            "Usar mensalidade personalizada",
            key=f"daycare_personalizado_{versao_plano}",
            help="Marque apenas para contratos com valor diferente da tabela, inclusive planos de vários cães."
        )
        if usar_mensalidade_personalizada:
            valor_pago_mensal = st.number_input(
                "Valor mensal efetivamente pago (total de todos os cães)",
                min_value=0.0, value=valor_padrao, step=0.01, format="%.2f",
                key=f"daycare_valor_personalizado_{versao_plano}",
                help="Informe o valor total mensal do daycare para os cães deste orçamento."
            )
        else:
            valor_pago_mensal = valor_padrao

        if valor_pago_mensal > 0:
            valor_daycare_por_dia = arredondar_moeda(Decimal(str(valor_pago_mensal)) / (4 * frequencia_plano))
            st.info(
                f"Mensalidade considerada: {formatar_moeda(valor_pago_mensal)} | "
                f"Abatimento por dia coincidente: {formatar_moeda(valor_daycare_por_dia)}"
                + (" (total dos cães)" if st.session_state.num_caes > 1 else "")
            )
    else:
        st.session_state.pop("contexto_plano_daycare", None)

    with st.form("orcamento_form"):
        st.markdown("---")
        st.subheader("🐶 Nomes dos Pets")
        nomes_caes = []
        if st.session_state.num_caes > 0:
            for i in range(st.session_state.num_caes):
                nomes_caes.append(st.text_input(f"Nome do Cão {i+1}", key=f"nome_cao_{i}", placeholder=f"Nome do Cão {i+1}"))
        st.markdown("---")
        st.subheader("🗓️ Período da Estadia")
        col3, col4 = st.columns(2)
        with col3:
            data_entrada = st.date_input("Data de Entrada", format="DD/MM/YYYY")
            horario_entrada = st.time_input("Horário de Entrada", value=time(14, 0))
        with col4:
            data_saida = st.date_input("Data de Saída", format="DD/MM/YYYY")
            horario_saida = st.time_input(
                "Horário de Saída", value=time(9, 0),
                help="Diária das 07h às 07h: saída até 09h sem adicional, até 14h meia diária, após 14h uma diária. Domingo: saída das 13h às 14h, com meia diária."
            )
        
        st.subheader("Desconto comercial")
        percentual_desconto = st.number_input(
            "Desconto negociado (%)", min_value=0.0, max_value=100.0,
            value=0.0, step=0.5, format="%.2f",
            help="Opcional. Aplica-se ao saldo da hospedagem após eventual abatimento da creche. Deixe 0 para não conceder desconto."
        )
        observacao = st.text_area("Observações", placeholder="Digite aqui alguma observação...")
        
        st.markdown("<br>", unsafe_allow_html=True)
        submitted = st.form_submit_button("Calcular Orçamento")

# --- EXIBIÇÃO DO RESULTADO ---
if submitted:
    if df_precos.empty and not ultimas_vagas:
        st.error("Falha ao carregar dados. Verifique a planilha.")
    elif cliente_daycare and not dias_plano_daycare:
        st.warning("Selecione os dias da semana do plano de creche.")
    elif cliente_daycare and valor_pago_mensal <= 0:
        st.error("O valor do plano de creche precisa ser positivo. Verifique a tabela de preços ou informe a mensalidade personalizada.")
    elif not nome_dono.strip() or not all(nome.strip() for nome in nomes_caes):
        st.warning("Por favor, preencha o nome do responsável e de todos os cães.")
    else:
        with st.spinner("Calculando..."):
            entrada_datetime = datetime.combine(data_entrada, horario_entrada)
            saida_datetime = datetime.combine(data_saida, horario_saida)
            if data_saida.weekday() == 6 and not (time(13, 0) <= horario_saida <= time(14, 0)):
                st.warning("Aos domingos, a saída é das 13h às 14h, com meia diária. Confira o horário antes de enviar a proposta.")
            
            resultado_base = calcular_orcamento_base(
                df_precos, st.session_state.num_caes, entrada_datetime, saida_datetime, alta_temporada, ultimas_vagas
            )
            
            if resultado_base[0] is not None:
                qtd_diarias, valor_diaria, valor_total_base = resultado_base
                desconto = 0
                dias_coincidentes = 0

                # O tipo de tarifa não interfere no direito ao abatimento da creche.
                if cliente_daycare:
                    desconto, dias_coincidentes = calcular_desconto_daycare(
                        entrada_datetime, saida_datetime, dias_plano_daycare, valor_pago_mensal, valor_total_base
                    )

                desconto, subtotal_apos_creche, desconto_negociado, valor_final = calcular_descontos_finais(
                    valor_total_base, desconto, percentual_desconto
                )
                desconto_total = arredondar_moeda(Decimal(str(desconto)) + Decimal(str(desconto_negociado)))
                
                st.markdown("---")
                st.subheader("💰 Orçamento Estimado")
                st.success(f"Orçamento para **{nome_dono}** gerado com sucesso!")
                
                diarias_formatadas = formatar_diarias_fracao(qtd_diarias)
                valor_diaria_formatado = formatar_moeda(valor_diaria)
                valor_bruto_formatado = formatar_moeda(valor_total_base)
                desconto_formatado = "- " + formatar_moeda(desconto)
                subtotal_formatado = formatar_moeda(subtotal_apos_creche)
                desconto_negociado_formatado = "- " + formatar_moeda(desconto_negociado)
                percentual_formatado = formatar_percentual(percentual_desconto)
                valor_final_formatado = formatar_moeda(valor_final)
                help_text = f"Abatimento de {dias_coincidentes} dia(s) do plano (base de quatro semanas)." if dias_coincidentes > 0 else ("Nenhum dia do plano coincidiu." if cliente_daycare else "Cliente avulso: não se aplica.")

                st.markdown(f"""
                    <div class="results-grid">
                        <div class="metric-box">
                            <div class="metric-label">Diárias Cobradas</div>
                            <div class="metric-value">{diarias_formatadas}</div>
                        </div>
                        <div class="metric-box">
                            <div class="metric-label">Valor da Diária (por pet)</div>
                            <div class="metric-value">{valor_diaria_formatado}</div>
                        </div>
                        <div class="metric-box">
                            <div class="metric-label">Valor Bruto Hotel</div>
                            <div class="metric-value">{valor_bruto_formatado}</div>
                        </div>
                        <div class="metric-box" title="{help_text}">
                            <div class="metric-label">Desconto Daycare</div>
                            <div class="metric-value green">{desconto_formatado}</div>
                        </div>
                        <div class="metric-box">
                            <div class="metric-label">Subtotal após creche</div>
                            <div class="metric-value">{subtotal_formatado}</div>
                        </div>
                        <div class="metric-box">
                            <div class="metric-label">Desconto comercial ({percentual_formatado})</div>
                            <div class="metric-value green">{desconto_negociado_formatado}</div>
                        </div>
                    </div>
                    <div class="final-value-box">
                        <div class="metric-label"><strong>Valor Final Estimado</strong></div>
                        <div class="metric-value">{valor_final_formatado}</div>
                    </div>
                """, unsafe_allow_html=True)
                
                st.markdown("<br>", unsafe_allow_html=True)

                brasilia_tz = pytz.timezone('America/Sao_Paulo')
                now_brasilia = datetime.now(pytz.utc).astimezone(brasilia_tz)

                dados_para_salvar = [
                    now_brasilia.strftime("%d/%m/%Y"),
                    now_brasilia.strftime("%H:%M:%S"),
                    nome_dono,
                    ", ".join(nomes_caes),
                    entrada_datetime.strftime("%d/%m/%Y"), 
                    entrada_datetime.strftime("%H:%M"),   
                    saida_datetime.strftime("%d/%m/%Y"),   
                    saida_datetime.strftime("%H:%M"),     
                    st.session_state.tipo_cliente,
                    "Alta - últimas vagas" if ultimas_vagas else ("Alta" if alta_temporada else "Normal"),
                    f"{qtd_diarias:.2f}".replace('.', ','), 
                    f"{valor_diaria:.2f}".replace('.', ','), 
                    f"{desconto_total:.2f}".replace('.', ','),  # Soma dos abatimentos, mesmo campo histórico de desconto
                    f"{valor_final:.2f}".replace('.', ',')      
                ]
                salvar_orcamento_gsheet(dados_para_salvar)
                
                dados_para_pdf = {
                    "data_orcamento": now_brasilia.strftime('%d/%m/%Y'),
                    "nome_dono": nome_dono,
                    "nomes_caes": ", ".join(nomes_caes),
                    "data_entrada": data_entrada.strftime('%d/%m/%Y'),
                    "horario_entrada": horario_entrada.strftime('%H:%M'),
                    "data_saida": data_saida.strftime('%d/%m/%Y'),
                    "horario_saida": horario_saida.strftime('%H:%M'),
                    "diarias_cobradas": diarias_formatadas,
                    "valor_diaria": valor_diaria,
                    "valor_bruto": valor_total_base,
                    "desconto": desconto,
                    "ultimas_vagas": ultimas_vagas,
                    "modalidade": modalidade,
                    "percentual_desconto": percentual_desconto,
                    "desconto_negociado": desconto_negociado,
                    "dias_coincidentes": dias_coincidentes,
                    "valor_final": valor_final,
                    "observacao": observacao 
                }
                
                pdf_bytes = gerar_proposta_pdf(dados_para_pdf)
                
                st.download_button(
                    label="📄 Download da Proposta em PDF",
                    data=pdf_bytes,
                    file_name=f"Proposta_{nome_dono.replace(' ', '_')}_{now_brasilia.strftime('%Y%m%d')}.pdf",
                    mime="application/pdf"
                )