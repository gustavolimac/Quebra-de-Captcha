import os
import sys
import csv
import time
import base64
from datetime import datetime


# Pasta base: onde está o .exe (quando empacotado) ou o .py (quando rodando normal).
# Dentro de um .exe, __file__ aponta para uma pasta temporária, por isso usamos
# sys.executable quando o programa está "congelado" (frozen) pelo PyInstaller.
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def pausar_antes_de_sair():
    # Mantém a janela aberta quando o programa é executado com duplo-clique (.exe)
    try:
        input("\nPressione ENTER para sair...")
    except Exception:
        pass

from webdriver_manager.chrome import ChromeDriverManager
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ====================== CONFIGURAÇÕES ======================
# Site do Extrato de Débito (ASP.NET / SEFAZ-BA). NÃO tem captcha.
LINK = ("https://servicos.sefaz.ba.gov.br/sistemas/DSCRE/SSL/ASLibrary/Login"
        "?ReturnUrl=%7e%2fModulos%2fRestrito%2fExtratoDebito.aspx")
ARQUIVO_CSV = os.path.join(BASE_DIR, "credenciais.csv")

# Pasta onde os PDFs do Extrato de Débito serão salvos (ao lado do .exe/.py)
PASTA_DOWNLOAD = os.path.join(BASE_DIR, "extratos")
os.makedirs(PASTA_DOWNLOAD, exist_ok=True)

# Seletores da tela de login (pegos da própria página)
ID_CAMPO_LOGIN  = "PHCentro_userLogin"   # By.ID (usuário)
ID_CAMPO_SENHA  = "PHCentro_userPass"    # By.ID (senha)
ID_BOTAO_ENTRAR = "PHCentro_btnLogin"    # By.ID (botão Entrar)

TEMPO_ESPERA   = 20
PAUSA_MAX      = 20              # pausa máxima (segundos) entre tentativas
MAX_TENTATIVAS = 3              # tentativas por credencial (sem captcha, só p/ falhas pontuais)
# ===========================================================


# --- Lê as credenciais do CSV (cabeçalho: login,senha,cnpj,empresa) ---
if not os.path.exists(ARQUIVO_CSV):
    print(f"Não encontrei o arquivo: {ARQUIVO_CSV}")
    print("Coloque o 'credenciais.csv' na MESMA pasta deste programa.")
    pausar_antes_de_sair()
    raise SystemExit

credenciais = []
with open(ARQUIVO_CSV, newline="", encoding="utf-8-sig") as f:
    amostra = f.read(1024)
    f.seek(0)
    # detecta ; ou , automaticamente
    delimitador = ";" if amostra.count(";") >= amostra.count(",") else ","
    leitor = csv.DictReader(f, delimiter=delimitador)

    # normaliza os nomes das colunas (tira espaços e deixa minúsculo)
    leitor.fieldnames = [c.strip().lower() for c in leitor.fieldnames]
    print("Colunas encontradas:", leitor.fieldnames)

    for linha in leitor:
        login = (linha.get("login") or "").strip()
        senha = (linha.get("senha") or "").strip()
        empresa = (linha.get("empresa") or "").strip()
        if login:
            credenciais.append((login, senha, empresa))

if not credenciais:
    print("Nenhuma credencial encontrada em", ARQUIVO_CSV)
    pausar_antes_de_sair()
    raise SystemExit


# --- Remove caracteres inválidos para nome de arquivo no Windows ---
def nome_seguro(texto):
    for c in '<>:"/\\|?*':
        texto = texto.replace(c, "")
    return " ".join(texto.split()).strip()


# --- Lê mensagens de erro/aviso exibidas na página ---
def ler_mensagem_erro(driver):
    seletores = [
        "[id*='msgErro']", "[id*='Erro']", ".alert", ".alert-error",
        ".alert-danger", "[class*='mensagem']", "[class*='erro']", ".validacao",
    ]
    textos = []
    for sel in seletores:
        for el in driver.find_elements(By.CSS_SELECTOR, sel):
            try:
                if not el.is_displayed():
                    continue
            except Exception:
                pass
            t = (el.text or "").strip()
            if t:
                textos.append(t)
    return " | ".join(dict.fromkeys(textos))


# --- Gera o PDF da página inteira usando o Chrome (sem janela de imprimir) ---
def salvar_pagina_como_pdf(driver, caminho_destino):
    resultado = driver.execute_cdp_cmd("Page.printToPDF", {
        "printBackground": True,   # imprime cores/fundo como no Ctrl+P
        "landscape": False,
        "paperWidth": 8.27,        # A4 em polegadas
        "paperHeight": 11.69,
        "marginTop": 0.4,
        "marginBottom": 0.4,
        "marginLeft": 0.4,
        "marginRight": 0.4,
        "preferCSSPageSize": True,
    })
    with open(caminho_destino, "wb") as pdf:
        pdf.write(base64.b64decode(resultado["data"]))


# --- Abre o navegador ---
opcoes = Options()
# deixa a janela grande para a página renderizar completa antes de virar PDF
opcoes.add_argument("--start-maximized")
navegador = webdriver.Chrome(
    service=Service(ChromeDriverManager().install()), options=opcoes
)
espera = WebDriverWait(navegador, TEMPO_ESPERA)

try:
    for login, senha, empresa in credenciais:
        print(f"\n--- Credencial: {login} ---")
        sucesso = False

        tentativa = 0
        while not sucesso and tentativa < MAX_TENTATIVAS:
            tentativa += 1
            print(f"[{login}] Tentativa {tentativa}/{MAX_TENTATIVAS}")
            try:
                # Sessão limpa + abre a tela de login
                navegador.delete_all_cookies()
                navegador.get(LINK)

                # Preenche usuário e senha
                campo_login = espera.until(
                    EC.visibility_of_element_located((By.ID, ID_CAMPO_LOGIN))
                )
                campo_login.clear()
                campo_login.send_keys(login)

                campo_senha = navegador.find_element(By.ID, ID_CAMPO_SENHA)
                campo_senha.clear()
                campo_senha.send_keys(senha)

                # Clica em Entrar. O botão real (PHCentro_btnLogin) fica com
                # display:none (o "Entrar" visível é um <label for=...>), então o
                # clique normal dá "element not interactable". Disparamos via JS,
                # que aciona o submit do ASP.NET mesmo com o botão escondido.
                botao_entrar = navegador.find_element(By.ID, ID_BOTAO_ENTRAR)
                navegador.execute_script("arguments[0].click();", botao_entrar)

                # Espera sair da tela de login (sucesso vai para ExtratoDebito.aspx)
                try:
                    espera.until(lambda d: "login" not in d.current_url.lower())
                except Exception:
                    pass
                time.sleep(2)

                if "login" in navegador.current_url.lower():
                    msg = ler_mensagem_erro(navegador)
                    print(f"[{login}] Continua no login. Mensagem da página: {msg!r}")
                    time.sleep(min(tentativa * 2, PAUSA_MAX))
                    continue   # tenta de novo

                # --- Logou! O extrato já aparece pronto ---
                print(f"[{login}] Login OK — gerando PDF do extrato")
                sucesso = True

                # Garante que a página terminou de carregar
                try:
                    espera.until(lambda d: d.execute_script(
                        "return document.readyState") == "complete")
                except Exception:
                    pass
                time.sleep(2)

                # Monta o nome do arquivo no padrão pedido
                nome_empresa = empresa or "EMPRESA"
                mes_ano = datetime.now().strftime("%m-%Y")   # ex.: 12-2026
                novo_nome = nome_seguro(f"Extrato de Débito - {nome_empresa} {mes_ano}") + ".pdf"
                destino = os.path.join(PASTA_DOWNLOAD, novo_nome)
                # se já existir, acrescenta o login para não sobrescrever
                if os.path.exists(destino):
                    base, ext = os.path.splitext(destino)
                    destino = f"{base} ({login}){ext}"

                # Gera o PDF da página inteira
                try:
                    salvar_pagina_como_pdf(navegador, destino)
                    print(f"[{login}] PDF salvo como: {os.path.basename(destino)}")
                except Exception as e_pdf:
                    print(f"[{login}] Falha ao gerar o PDF: {e_pdf}")

                break   # credencial concluída

            except Exception as e:
                print(f"[{login}] Erro na tentativa {tentativa}:", e)
                time.sleep(min(tentativa * 2, PAUSA_MAX))

        if not sucesso:
            print(f"[{login}] Não consegui entrar após {MAX_TENTATIVAS} tentativas — pulando esta credencial")

        print(f"[{login}] Indo para a próxima credencial...")
        time.sleep(2)

    print("\n=== Concluído! PDFs salvos na pasta:", PASTA_DOWNLOAD, "===")

finally:
    try:
        navegador.quit()
    except Exception:
        pass
    pausar_antes_de_sair()
