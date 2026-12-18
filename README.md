# Automatização SEFAZ-BA — Resumo Fiscal e Extrato de Débito

Dois programas em Python que automatizam a extração de PDFs no portal da SEFAZ-BA,
lendo as contas de uma planilha (`credenciais.csv`) e processando uma atrás da outra,
sem precisar ficar logando e baixando manualmente.

| Script | O que faz | Captcha? | Pasta dos PDFs |
|--------|-----------|----------|----------------|
| `Resumo_fiscal.py` | **Resumo Fiscal Completo** | Sim (resolvido automaticamente) | `pdfs/` |
| `extrato_debito.py` | **Extrato de Débito** | Não | `extratos/` |

---

## 1. O que cada programa faz, passo a passo

### `Resumo_fiscal.py` — Resumo Fiscal Completo
1. Lê as contas do `credenciais.csv`.
2. Para cada conta:
   - Abre a tela de login, tira um print do **captcha** e resolve pelo serviço **Anti-Captcha**.
   - Preenche login, senha e captcha e clica em **Entrar** (tenta até **3 vezes**; cada tentativa gasta 1 captcha).
   - Entra em **Relatório → Resumo Fiscal Completo**.
   - Preenche o **CNPJ** (só os dígitos) e clica em **Pesquisar**.
   - Clica em **Exportar PDF** e salva o arquivo como `Resumo Fiscal - <empresa> <mês-ano>.pdf`.
   - Desloga (**Usuário → Sair**) e vai para a próxima conta.
3. No fim, gera um **relatório** (veja a seção 5).

### `extrato_debito.py` — Extrato de Débito
1. Lê as contas do `credenciais.csv`.
2. Para cada conta:
   - Abre a tela de login (**sem captcha**), preenche login e senha e entra.
   - O extrato já aparece pronto; o programa gera o PDF da página inteira
     (recurso interno do Chrome, equivalente a um `Ctrl+P → Salvar como PDF`).
   - Salva como `Extrato de Débito - <empresa> <mês-ano>.pdf`.
   - Limpa a sessão e vai para a próxima conta.

> O `<mês-ano>` é a data atual, no formato `12-2026`.

---

## 2. A planilha `credenciais.csv`

É o único arquivo que você precisa editar no dia a dia. Formato (com cabeçalho):

```csv
login, senha, cnpj, empresa
4495470700, jes2021, 01.427.611/0001-83, Jose Paulo Fonseca Santiago
22624722300, outrasenha, 12.345.678/0001-90, PEDRO HENRIQUE - Matriz
```

Colunas:
- **login** — usuário do portal.
- **senha** — senha do portal.
- **cnpj** — CNPJ a pesquisar (pode ter pontos, barra e traço; o programa usa só os números). *Usado só no Resumo Fiscal.*
- **empresa** — o nome que vai no **nome do arquivo PDF**.

Regras importantes:
- A **primeira linha é o cabeçalho** e não deve ser apagada.
- Uma conta por linha.
- O arquivo precisa ficar na **mesma pasta** do programa (`.py` ou `.exe`).

---

## 3. O que é preciso ter na máquina

- **Google Chrome** instalado.
- **Internet** (o programa baixa sozinho o driver do Chrome na primeira execução; o Resumo Fiscal também usa internet para resolver o captcha).
- Uma **chave do Anti-Captcha** com saldo (só para o Resumo Fiscal). A chave fica configurada dentro do `Resumo_fiscal.py`.

### Rodando pelo `.exe` (mais simples)
Não precisa de Python instalado. Veja a seção 4.

### Rodando pelo código `.py` (para quem tem Python)
Instale as bibliotecas uma vez:

```powershell
python -m pip install selenium webdriver-manager anticaptchaofficial
```

Depois rode:

```powershell
python Resumo_fiscal.py
```

```powershell
python extrato_debito.py
```

---

## 4. Como usar os programas (`.exe`)

1. Deixe o `.exe` numa pasta **junto com o `credenciais.csv`**.
2. Dê **duplo-clique** no `.exe`.
3. Abre uma janela preta mostrando o progresso (qual conta está processando).
4. Os PDFs aparecem numa subpasta ao lado do `.exe`:
   - `pdfs/` → Resumo Fiscal
   - `extratos/` → Extrato de Débito
5. No fim aparece **"Pressione ENTER para sair..."** — é só apertar Enter para fechar.

> **Aviso do Windows (SmartScreen):** na primeira vez pode aparecer uma tela azul
> *"O Windows protegeu o seu PC"*. Clique em **"Mais informações" → "Executar assim mesmo"**.
> Isso acontece porque o `.exe` não é assinado digitalmente — é normal.

---

## 5. O relatório final (Resumo Fiscal)

Ao terminar, o `Resumo_fiscal.py` mostra no console e salva **ao lado do programa**:

- **`relatorio_resumo_fiscal.txt`** — lista dividida em:
  - **OK (concluídos, pode retirar da lista)** → conta, empresa e nome do PDF gerado.
  - **FALHAS (rodar novamente)** → conta, empresa e o motivo (ex.: *login não efetuado após 3 tentativas*, *logou mas não gerou o PDF*).
- **`credenciais_falhas.csv`** — um CSV no **mesmo formato do `credenciais.csv`**, só com as contas que **falharam**.

Para reprocessar só as que faltaram: renomeie o `credenciais_falhas.csv` para `credenciais.csv`
(guardando o original em outro lugar) e rode o programa de novo.

Exemplo do relatório:

```
============================================================
RELATÓRIO - RESUMO FISCAL COMPLETO
Data: 16/12/2026 15:10:22
Total: 5  |  OK: 3  |  Falhas: 2
============================================================

--- OK (concluídos, pode retirar da lista) ---
  4495470700 - Jose Paulo Fonseca Santiago  ->  Resumo Fiscal - Jose Paulo Fonseca Santiago 12-2026.pdf

--- FALHAS (rodar novamente) ---
  11122233300 - Empresa X  ->  login não efetuado após 3 tentativas
```

---

## 6. Como gerar os `.exe` (quando mudar o código)

Sempre que o código for alterado, é preciso **gerar o `.exe` de novo** (ele é uma "foto" do código).

Instale o PyInstaller uma vez:

```powershell
python -m pip install pyinstaller
```

Gere cada programa:

```powershell
python -m PyInstaller --onefile --console --name "Resumo Fiscal" --collect-all selenium --collect-all webdriver_manager --collect-all anticaptchaofficial Resumo_fiscal.py
```

```powershell
python -m PyInstaller --onefile --console --name "Extrato de Debito" --collect-all selenium --collect-all webdriver_manager extrato_debito.py
```

O `.exe` pronto fica na pasta **`dist/`**. As pastas `build/` e os arquivos `.spec` são lixo
de compilação e podem ser apagados.

O que cada parte do comando significa:
- `--onefile` → um único arquivo `.exe`.
- `--console` → mantém a janela preta com as mensagens.
- `--name "..."` → nome do `.exe`.
- `--collect-all ...` → força empacotar as bibliotecas que o PyInstaller não detecta sozinho (sem isso dá `ModuleNotFoundError`).

---

## 7. Estrutura de pastas

```
Automatização em Python - Quebra do captha/
├── Resumo_fiscal.py            # Resumo Fiscal (quebra captcha)
├── extrato_debito.py           # Extrato de Débito (sem captcha)
├── credenciais.csv             # suas contas (login, senha, cnpj, empresa)
├── README.md                   # este arquivo
├── pdfs/                        # PDFs do Resumo Fiscal (criada automaticamente)
├── extratos/                   # PDFs do Extrato de Débito (criada automaticamente)
└── dist/                       # os .exe prontos (criada pelo PyInstaller)
```

---

## 8. Problemas comuns

| Problema | Causa provável | Solução |
|----------|----------------|---------|
| A janela fecha na hora (ex.: "0.065s") | Está rodando com um Python **sem as bibliotecas** instaladas | Rode pelo `.exe`, ou instale as bibliotecas (seção 3) |
| `Não encontrei o arquivo: credenciais.csv` | O CSV não está na mesma pasta do programa | Coloque o `credenciais.csv` junto do `.exe`/`.py` |
| Captcha falhando sempre | Sem saldo no Anti-Captcha ou chave inválida | Verifique o saldo/chave da conta Anti-Captcha |
| `ModuleNotFoundError` ao abrir o `.exe` | Faltou `--collect-all` ao gerar | Gere de novo com os comandos da seção 6 |
| Conta aparece em FALHAS | Login/senha errados, site fora do ar ou CNPJ inválido | Confira os dados no CSV e rode de novo pelo `credenciais_falhas.csv` |

---

## 9. Segurança

O `credenciais.csv` guarda **logins e senhas em texto puro**. Mantenha essa pasta
em local privado e **não compartilhe** o CSV nem os `.exe` acompanhados dele.
