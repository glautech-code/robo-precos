# Robô de erro de preço: câmeras e violões

Lê o Promobit e canais públicos do Telegram e avisa você no Telegram. Ele não compra nada.

## Ligar (pelo computador, uns 10 passos)

1. No Telegram, abra o **@BotFather**, mande `/newbot` e copie o token. Não mostre o token a ninguém.
2. Abra a conversa com o robô criado e mande `oi`.
3. No GitHub, crie um repositório **público** (em público o GitHub Actions é gratuito; os segredos continuam ocultos).
4. Descompacte o zip e envie todos os arquivos, inclusive a pasta `.github` (no Mac, Cmd+Shift+. mostra pastas ocultas).
5. Em **Settings > Secrets and variables > Actions**, crie o segredo `TELEGRAM_TOKEN`.
6. Em **Actions > Robo de precos > Run workflow**, rode uma vez. O robô manda seu ID no Telegram.
7. Crie o segredo `TELEGRAM_CHAT_ID` com esse número.
8. Rode de novo com o modo `teste`. Chegou a mensagem? Está ligado.
9. Rode com o modo `simular` e veja no registro quantas fontes responderam.

O GitHub roda a cada 10 minutos, mas pode atrasar, e pausa o agendamento após 60 dias sem atividade no repositório.

## Mais rápido: no seu computador (a cada 3 minutos)

Linux/Mac: `TELEGRAM_TOKEN=... TELEGRAM_CHAT_ID=... python3 robo.py loop`

Windows (PowerShell): `$env:TELEGRAM_TOKEN="..."; $env:TELEGRAM_CHAT_ID="..."; python robo.py loop`

Não use os dois ao mesmo tempo, senão os avisos vêm em dobro.

## Ajustar (config.json)

- `preco_suspeito`: abaixo deste valor, em reais, vira alerta 🚨. São estimativas; ajuste ao seu gosto.
- `desconto_minimo_pct`: desconto que gera alerta 🔥.
- `palavras` e `ignorar`: o que procurar e o que descartar.
- `acessorios`: descarta só quando vem antes do produto ("capa para violão").
- `canais_telegram`: canais públicos a acompanhar.

# Contratações públicas para a Glautech

`licitacoes.py` lê as contratações abertas no PNCP e manda um resumo de segunda a sábado, por volta das 8h17. Ajuste em `licitacoes.json`: `buscas` (estado e modalidade; `"uf": ""` é o Brasil todo; 4 concorrência, 6 pregão, 8 dispensa), `valor_maximo`, cidades com destaque e termos.

# Editais de projetos (fomento, desafios e prêmios)

`editais.py` lê editais.tech, CaptaSafe, FAPEMIG e Desafios Enap todo dia, por volta das 8h41, dá uma nota de combinação com o portfólio e avisa só dos novos. Ajuste em `editais.json`: `portfolio`, `fora_do_perfil` e as notas mínimas.
