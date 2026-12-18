import os
import sys
import csv
import time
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
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from anticaptchaofficial.imagecaptcha import imagecaptcha

# ====================== CONFIGURAÇÕES ======================
CHAVE_API = os.environ.get("ANTICAPTCHA_KEY", "0c0ae81401740c523c7d9422af7ff434")
LINK = "https://efisc.sefaz.ba.gov.br/efiscalizacao/jsp/login/login.jsf"
ARQUIVO_CSV = os.path.join(BASE_DIR, "credenciais.csv")

# Pasta onde os PDFs do Resumo Fiscal serão baixados (ao lado do .exe/.py)
PASTA_DOWNLOAD = os.path.join(BASE_DIR, "pdfs")
os.makedirs(PASTA_DOWNLOAD, exist_ok=True)

# O CNPJ de cada credencial vem da planilha (coluna "cnpj").
# Na página o CNPJ é dividido em dois campos:
ID_CNPJ_BASE       = "form:cnpjBase"      # parte antes da "/" (ex.: 01.427.611) - já vem preenchida
ID_CNPJ_SUFIXO     = "form:cnpjSufixo"    # parte depois da "/" (ex.: 0001-83) - é o que falta
ID_BOTAO_PESQUISAR = "form:btnPesquisar"  # botão Pesquisar do Resumo Fiscal

# Seletores dos elementos da tela de login
ID_CAMPO_LOGIN        = "frmLogin:txtLogin"                  # By.ID
CSS_CAMPO_SENHA       = "#frmLogin input[type='password']"  # By.CSS_SELECTOR (campo sem id)
XPATH_IMAGEM_CAPTCHA  = "//img[contains(@src,'captcha')]"   # By.XPATH (imagem sem id)
ID_CAMPO_CAPTCHA      = "frmLogin:captchaInput"             # By.ID
ID_BOTAO_ENTRAR       = "frmLogin:btnEntrar"               # By.ID (é um <a>)

CAPTCHA_CASE_SENSITIVE  = True    # True se diferenciar maiúsculas/minúsculas
CAPTCHA_SOMENTE_NUMEROS = False   # True se o captcha tiver só números
TEMPO_ESPERA   = 20
PAUSA_MAX      = 30               # pausa máxima (segundos) entre tentativas de login
MAX_TENTATIVAS = 3               # máximo de tentativas por credencial (cada uma gasta 1 captcha)
# ===========================================================

# --- Solucionador de captcha ---
solver = imagecaptcha()
solver.set_verbose(1)
solver.set_key(CHAVE_API)
if CAPTCHA_CASE_SENSITIVE:
    solver.set_case(True)
if CAPTCHA_SOMENTE_NUMEROS:
    solver.set_numeric(1)

# --- Lê as credenciais do CSV (cabeçalho: login,senha) ---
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
        cnpj = (linha.get("cnpj") or "").strip()
        empresa = (linha.get("empresa") or "").strip()
        if login:
            credenciais.append((login, senha, cnpj, empresa))

if not credenciais:
    print("Nenhuma credencial encontrada em", ARQUIVO_CSV)
    pausar_antes_de_sair()
    raise SystemExit

# --- Preenche um campo lidando com máscaras JS ---
def preencher_campo(driver, elemento, valor):
    try:
        elemento.click()
    except Exception:
        pass
    # limpa de verdade (clear() às vezes não dispara os eventos da máscara)
    elemento.send_keys(Keys.CONTROL, "a")
    elemento.send_keys(Keys.DELETE)
    elemento.send_keys(valor)
    # se a máscara ignorou o send_keys, força via JavaScript + eventos
    digitos_atual = "".join(c for c in (elemento.get_attribute("value") or "") if c.isdigit())
    if digitos_atual != valor:
        driver.execute_script(
            "arguments[0].value = arguments[1];"
            "arguments[0].dispatchEvent(new Event('input',  {bubbles:true}));"
            "arguments[0].dispatchEvent(new Event('change', {bubbles:true}));"
            "arguments[0].dispatchEvent(new Event('blur',   {bubbles:true}));",
            elemento, valor,
        )
    return elemento.get_attribute("value")


# --- Espera um NOVO PDF (que não existia antes) terminar de baixar ---
def esperar_novo_download(pasta, antes, timeout=60):
    fim = time.time() + timeout
    while time.time() < fim:
        atuais = set(os.listdir(pasta))
        novos = atuais - antes
        baixando = [f for f in novos if f.endswith(".crdownload")]
        pdfs_novos = [os.path.join(pasta, f) for f in novos if f.lower().endswith(".pdf")]
        if pdfs_novos and not baixando:
            return max(pdfs_novos, key=os.path.getmtime)
        time.sleep(1)
    return None


# --- Remove caracteres inválidos para nome de arquivo no Windows ---
def nome_seguro(texto):
    for c in '<>:"/\\|?*':
        texto = texto.replace(c, "")
    return " ".join(texto.split()).strip()


# --- Lê mensagens de alerta/erro exibidas na página (Bootstrap/JSF) ---
def ler_mensagem_erro(driver):
    seletores = [
        ".alert", ".alert-error", ".alert-danger",
        ".ui-messages", ".rich-messages", ".rich-messages-label",
        "[class*='mensagem']", "[class*='erro']", ".msg", ".growl-message",
    ]
    textos = []
    for sel in seletores:
        for el in driver.find_elements(By.CSS_SELECTOR, sel):
            t = (el.text or "").strip()
            if t:
                textos.append(t)
    # remove duplicados preservando a ordem
    return " | ".join(dict.fromkeys(textos))


# --- Monta e salva o relatório final (console + arquivos) ---
def salvar_relatorio(resultados):
    oks = [r for r in resultados if r["status"] == "OK"]
    falhas = [r for r in resultados if r["status"] != "OK"]

    linhas = []
    linhas.append("=" * 60)
    linhas.append("RELATÓRIO - RESUMO FISCAL COMPLETO")
    linhas.append("Data: " + datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
    linhas.append(f"Total: {len(resultados)}  |  OK: {len(oks)}  |  Falhas: {len(falhas)}")
    linhas.append("=" * 60)
    linhas.append("")
    linhas.append("--- OK (concluídos, pode retirar da lista) ---")
    if oks:
        for r in oks:
            linhas.append(f"  {r['login']} - {r['empresa'] or '(sem empresa)'}  ->  {r['detalhe']}")
    else:
        linhas.append("  (nenhum)")
    linhas.append("")
    linhas.append("--- FALHAS (rodar novamente) ---")
    if falhas:
        for r in falhas:
            linhas.append(f"  {r['login']} - {r['empresa'] or '(sem empresa)'}  ->  {r['detalhe']}")
    else:
        linhas.append("  (nenhuma)")
    linhas.append("")

    texto = "\n".join(linhas)
    print("\n" + texto)

    # salva o relatório em .txt (ao lado do .exe/.py)
    caminho_txt = os.path.join(BASE_DIR, "relatorio_resumo_fiscal.txt")
    try:
        with open(caminho_txt, "w", encoding="utf-8") as fr:
            fr.write(texto)
        print(f"Relatório salvo em: {caminho_txt}")
    except Exception as e:
        print("Não consegui salvar o relatório:", e)

    # gera um CSV só com as falhas (mesmo formato do credenciais.csv),
    # para você rodar de novo apenas as que faltaram
    if falhas:
        caminho_falhas = os.path.join(BASE_DIR, "credenciais_falhas.csv")
        try:
            with open(caminho_falhas, "w", newline="", encoding="utf-8-sig") as fc:
                w = csv.writer(fc)
                w.writerow(["login", "senha", "cnpj", "empresa"])
                for r in falhas:
                    w.writerow([r["login"], r["senha"], r["cnpj"], r["empresa"]])
            print(f"CSV só com as falhas salvo em: {caminho_falhas}")
        except Exception as e:
            print("Não consegui salvar o CSV de falhas:", e)


# --- Abre o navegador (configurado para baixar PDFs na PASTA_DOWNLOAD) ---
opcoes = Options()
opcoes.add_experimental_option("prefs", {
    "download.default_directory": PASTA_DOWNLOAD,
    "download.prompt_for_download": False,
    "plugins.always_open_pdf_externally": True,   # baixa o PDF em vez de abrir no visualizador
})
navegador = webdriver.Chrome(
    service=Service(ChromeDriverManager().install()), options=opcoes
)
espera = WebDriverWait(navegador, TEMPO_ESPERA)

resultados = []   # guarda o resultado de cada credencial para o relatório final

try:
    for login, senha, cnpj, empresa in credenciais:
        print(f"\n--- Credencial: {login} (CNPJ: {cnpj}) ---")
        sucesso = False
        status_final = "FALHA"      # vira "OK" só quando o PDF é salvo
        detalhe_final = "não concluído"

        tentativa = 0
        while not sucesso and tentativa < MAX_TENTATIVAS:   # tenta login/senha/captcha
            tentativa += 1
            print(f"[{login}] Tentativa {tentativa}/{MAX_TENTATIVAS}")
            try:
                navegador.get(LINK)   # recarrega = captcha novo a cada tentativa

                # Captura o captcha (só o <img>)
                imagem = espera.until(
                    EC.visibility_of_element_located((By.XPATH, XPATH_IMAGEM_CAPTCHA))
                )
                imagem.screenshot("captcha.png")

                # Resolve o captcha
                texto_captcha = solver.solve_and_return_solution("captcha.png")
                if texto_captcha == 0:
                    print(f"[{login}] Falha no captcha:", solver.error_code, "- tentando de novo")
                    time.sleep(min(tentativa * 2, PAUSA_MAX))
                    continue   # volta ao topo do laço de tentativas (NÃO pula a credencial)

                print(f"[{login}] Captcha resolvido:", texto_captcha)

                # Preenche login, senha e captcha
                navegador.find_element(By.ID, ID_CAMPO_LOGIN).send_keys(login)
                navegador.find_element(By.CSS_SELECTOR, CSS_CAMPO_SENHA).send_keys(senha)
                campo_captcha = navegador.find_element(By.ID, ID_CAMPO_CAPTCHA)
                campo_captcha.clear()
                campo_captcha.send_keys(texto_captcha)

                # Envia
                navegador.find_element(By.ID, ID_BOTAO_ENTRAR).click()

                # Verifica se saiu da tela de login (= logou)
                time.sleep(3)
                if "login.jsf" in navegador.current_url:
                    msg = ler_mensagem_erro(navegador)
                    print(f"[{login}] Continua no login. Mensagem da página: {msg!r}")
                    msg_low = msg.lower()

                    # Mostra o tipo provável do erro, mas tenta de novo em qualquer caso
                    palavras_credencial = [
                        "senha", "usuário", "usuario", "inválid", "invalid",
                        "incorret", "não cadastrad", "nao cadastrad", "bloquead",
                    ]
                    if any(p in msg_low for p in palavras_credencial):
                        print(f"[{login}] Login/senha reportados como inválidos — tentando de novo "
                              f"(pode ser margem de erro)")
                    else:
                        print(f"[{login}] Provável erro de captcha — nova tentativa")

                    time.sleep(min(tentativa * 2, PAUSA_MAX))
                    continue   # nunca desiste: repete até conseguir entrar

                # --- Logou! Entra em Relatórios > Resumo Fiscal Completo ---
                print(f"[{login}] Login OK")
                sucesso = True

                try:
                    menu_relatorios = espera.until(
                        EC.element_to_be_clickable((By.PARTIAL_LINK_TEXT, "Relatório"))
                    )
                    menu_relatorios.click()
                    print(f"[{login}] Abriu Relatórios")
                    time.sleep(1)  # submenu pode precisar de um instante

                    resumo = espera.until(
                        EC.element_to_be_clickable((By.PARTIAL_LINK_TEXT, "Resumo Fiscal"))
                    )
                    resumo.click()
                    print(f"[{login}] Abriu Resumo Fiscal Completo")
                    time.sleep(2)

                    # --- Preenche o CNPJ e clica em Pesquisar ---
                    try:
                        # Divide o CNPJ da planilha em base e sufixo (separados por "/")
                        if "/" in cnpj:
                            cnpj_base, cnpj_sufixo = cnpj.split("/", 1)
                        else:
                            cnpj_base, cnpj_sufixo = cnpj, ""
                        # Mantém apenas dígitos (remove ".", "/", "-" e espaços)
                        cnpj_base = "".join(c for c in cnpj_base if c.isdigit())
                        cnpj_sufixo = "".join(c for c in cnpj_sufixo if c.isdigit())

                        # Base: NÃO mexemos (já vem preenchida). Reeditar a base dispara um
                        # AJAX do JSF que re-renderiza o form e limpa o sufixo.
                        campo_base = espera.until(
                            EC.visibility_of_element_located((By.ID, ID_CNPJ_BASE))
                        )

                        # Sufixo: APAGA e REDIGITA (é o que funciona manualmente)
                        campo_sufixo = navegador.find_element(By.ID, ID_CNPJ_SUFIXO)
                        valor_sufixo = preencher_campo(navegador, campo_sufixo, cnpj_sufixo)

                        print(f"[{login}] CNPJ no campo -> base={campo_base.get_attribute('value')!r} "
                              f"sufixo={valor_sufixo!r} (esperado {cnpj_sufixo!r})")

                        # O campo chama calcularCNPJ() no onkeyup para validar e HABILITAR o botão.
                        # O send_keys é rápido demais e isso roda antes da máscara formatar, deixando
                        # o botão desabilitado. Chamamos a função do próprio site com o valor já completo.
                        try:
                            navegador.execute_script("calcularCNPJ(arguments[0]);", ID_BOTAO_PESQUISAR)
                        except Exception as e_calc:
                            print(f"[{login}] Aviso: calcularCNPJ não rodou: {e_calc}")
                        time.sleep(2)

                        # Botão Pesquisar: a página tira o "pointer-events: none" quando o CNPJ é válido
                        botao_pesquisar = navegador.find_element(By.ID, ID_BOTAO_PESQUISAR)
                        estilo = (botao_pesquisar.get_attribute("style") or "").replace(" ", "")
                        if "pointer-events:none" in estilo:
                            print(f"[{login}] Botão Pesquisar continua DESABILITADO — página considerou o CNPJ inválido")
                        else:
                            print(f"[{login}] Botão Pesquisar habilitado")
                        # Dispara o onclick original (A4J), funciona mesmo se o clique normal estiver bloqueado
                        navegador.execute_script("arguments[0].click();", botao_pesquisar)
                        print(f"[{login}] Pesquisar clicado")
                        time.sleep(3)  # espera o resultado carregar

                        # --- Exportar PDF ---
                        botao_pdf = espera.until(
                            EC.element_to_be_clickable((
                                By.XPATH,
                                "//a[contains(.,'PDF') or contains(@title,'PDF')]"
                                " | //button[contains(.,'PDF') or contains(@title,'PDF')]"
                                " | //input[contains(@value,'PDF') or contains(@title,'PDF')]"
                                " | //img[contains(@title,'PDF') or contains(@alt,'PDF')]"
                            ))
                        )
                        # Nome da empresa vem da planilha (coluna "empresa")
                        nome_empresa = empresa or "EMPRESA"

                        # "Foto" da pasta ANTES de exportar (para achar só o arquivo novo)
                        antes = set(os.listdir(PASTA_DOWNLOAD))

                        botao_pdf.click()
                        print(f"[{login}] Exportar PDF clicado")

                        # Espera o download NOVO terminar e renomeia no padrão pedido
                        baixado = esperar_novo_download(PASTA_DOWNLOAD, antes, timeout=60)
                        if baixado:
                            mes_ano = datetime.now().strftime("%m-%Y")   # ex.: 12-2026
                            novo_nome = nome_seguro(f"Resumo Fiscal - {nome_empresa} {mes_ano}") + ".pdf"
                            destino = os.path.join(PASTA_DOWNLOAD, novo_nome)
                            # se já existir um com o mesmo nome, acrescenta o login para não sobrescrever
                            if os.path.exists(destino):
                                base, ext = os.path.splitext(destino)
                                destino = f"{base} ({login}){ext}"
                            os.replace(baixado, destino)
                            print(f"[{login}] PDF salvo como: {os.path.basename(destino)}")
                            status_final = "OK"
                            detalhe_final = os.path.basename(destino)

                            # Apaga qualquer outro arquivo que o download tenha deixado (sobra)
                            for f in set(os.listdir(PASTA_DOWNLOAD)) - antes - {os.path.basename(destino)}:
                                try:
                                    os.remove(os.path.join(PASTA_DOWNLOAD, f))
                                    print(f"[{login}] Sobra removida: {f}")
                                except Exception:
                                    pass
                        else:
                            print(f"[{login}] Não encontrei o PDF baixado em {PASTA_DOWNLOAD}")
                            detalhe_final = "logou mas não gerou/baixou o PDF"

                    except Exception as e_cnpj:
                        detalhe_final = "erro ao preencher CNPJ / clicar em Pesquisar"
                        print(f"[{login}] Não achei o campo de CNPJ / botão Pesquisar:", e_cnpj)
                        print("\n===== CAMPOS, BOTÕES E LINKS DA PÁGINA (mande isto pro Claude) =====")
                        for inp in navegador.find_elements(By.TAG_NAME, "input"):
                            print(f"  input  id={inp.get_attribute('id')!r}  name={inp.get_attribute('name')!r}  type={inp.get_attribute('type')!r}  value={inp.get_attribute('value')!r}")
                        for b in navegador.find_elements(By.TAG_NAME, "button"):
                            print(f"  button id={b.get_attribute('id')!r}  texto={(b.text or '').strip()!r}")
                        for a in navegador.find_elements(By.TAG_NAME, "a"):
                            txt = (a.text or "").strip()
                            if txt:
                                print(f"  a      id={a.get_attribute('id')!r}  texto={txt!r}")
                        print("====================================================================\n")

                except Exception as e_menu:
                    detalhe_final = "logou mas não achou os menus Relatório/Resumo Fiscal"
                    print(f"[{login}] Não achei os menus:", e_menu)
                    # DIAGNÓSTICO: imprime todos os links visíveis da página
                    print("\n===== LINKS / MENUS DA PÁGINA (mande isto pro Claude) =====")
                    for a in navegador.find_elements(By.TAG_NAME, "a"):
                        txt = (a.text or "").strip()
                        idv = a.get_attribute("id") or ""
                        if txt:
                            print(f"  texto={txt!r}  id={idv!r}")
                    print("===========================================================\n")

                # --- Desloga: aperta em "Usuário" e depois em "Sair" ---
                try:
                    menu_usuario = espera.until(
                        EC.element_to_be_clickable((
                            By.XPATH,
                            "//button[contains(normalize-space(.),'Usuário')]"
                            " | //a[contains(normalize-space(.),'Usuário')]"
                        ))
                    )
                    menu_usuario.click()
                    time.sleep(1)  # espera o menu abrir

                    sair = espera.until(
                        EC.element_to_be_clickable((By.PARTIAL_LINK_TEXT, "Sair"))
                    )
                    sair.click()
                    print(f"[{login}] Deslogado (Usuário -> Sair)")
                    time.sleep(2)
                except Exception as e_logout:
                    print(f"[{login}] Falhou ao deslogar pelo menu: {e_logout} — encerrando pelos cookies")
                # Garante sessão limpa para o próximo login (vale mesmo se o Sair falhar)
                navegador.delete_all_cookies()

                break   # credencial concluída, sai do laço de tentativas

            except Exception as e:
                print(f"[{login}] Erro na tentativa {tentativa}:", e)
                time.sleep(min(tentativa * 2, PAUSA_MAX))
                # o while repete até sucesso ou atingir MAX_TENTATIVAS

        if not sucesso:
            detalhe_final = f"login não efetuado após {MAX_TENTATIVAS} tentativas"
            print(f"[{login}] Não consegui entrar após {MAX_TENTATIVAS} tentativas — pulando esta credencial")

        # registra o resultado desta credencial para o relatório final
        resultados.append({
            "login": login, "senha": senha, "cnpj": cnpj, "empresa": empresa,
            "status": status_final, "detalhe": detalhe_final,
        })

        print(f"[{login}] Indo para a próxima credencial...")
        time.sleep(2)

    print("\n=== Concluído! PDFs salvos na pasta:", PASTA_DOWNLOAD, "===")
    salvar_relatorio(resultados)

finally:
    try:
        navegador.quit()
    except Exception:
        pass
    if os.path.exists("captcha.png"):
        os.remove("captcha.png")
    pausar_antes_de_sair()
