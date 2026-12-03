# TokenTide

**LimitBar para Windows.** Widget de desktop que mostra, na lateral da tela, quanto você já usou dos limites do **Claude** (Claude Code / claude.ai) e do **Codex** (OpenAI).

![Faixa fina e card aberto](docs/preview.png)

- **Faixa fina** na borda da tela, com anéis: anel de fora = sessão de 5h, anel de dentro = semana.
- **Card completo** com barras, percentual e quanto falta para cada limite reiniciar.
- Clique em **‹** para abrir (o card estica para o lado) e em **›** para voltar.
- Cores de alerta: amarelo a partir de 70%, vermelho a partir de 90%.
- Fica sempre no topo, ancorado no canto inferior direito, e nunca sai da área visível.

*English: a small always-on-top Windows widget showing your Claude and Codex usage limits (5-hour session and weekly), inspired by CodexBar for macOS.*

## Requisitos

- Windows 10 ou 11
- [Claude Code](https://docs.claude.com/en/docs/claude-code) instalado (o comando `claude` no terminal), para os limites do Claude
- App do Codex usado pelo menos uma vez, para os limites do Codex
- Para rodar pelo código: Python 3.10+ e Pillow

## Instalação

### Opção 1: pelo código

```powershell
git clone https://github.com/splitrobh-ai/tokentide.git
cd tokentide
pip install -r requirements.txt
pythonw tokentide.pyw
```

### Opção 2: gerar um .exe

```powershell
.\build.ps1
```

O arquivo sai em `dist\TokenTide.exe`. Ele roda sem Python instalado.

## Primeiro uso

1. Abra o widget. Ele aparece no canto inferior direito.
2. Se o Claude mostrar **Entrar**, clique. Abre uma janela com `claude auth login`, que abre o navegador para você fazer login.
3. Depois do login, o widget atualiza sozinho em poucos segundos.
4. O Codex não precisa de login: os dados vêm dos registros locais do app.

## Comandos

| Ação | Como |
| --- | --- |
| Abrir / fechar o card | Clique em ‹ ou ›, ou duplo clique |
| Mover | Arraste com o botão esquerdo (a posição fica salva) |
| Atualizar agora | Botão ↻ no card ou menu do botão direito |
| Trocar estilo da faixa | Botão direito > Estilo da faixa (Anéis, Barras, Números) |
| Iniciar com o Windows | Botão direito > Iniciar com o Windows |
| Fechar | Botão direito > Sair |

## Como funciona

| Fonte | De onde vem | Frequência |
| --- | --- | --- |
| Claude | `GET https://api.anthropic.com/api/oauth/usage`, com o login do Claude Code em `%USERPROFILE%\.claude\.credentials.json` | a cada 3 min |
| Codex | último evento `rate_limits` em `%USERPROFILE%\.codex\sessions\**\rollout-*.jsonl` | a cada 30 s |

- Seu token do Claude **nunca sai do seu PC**, exceto na chamada para `api.anthropic.com`. Nada é enviado para outro lugar.
- Configuração e ícones ficam em `%LOCALAPPDATA%\TokenTide`.
- Os logos não vêm junto com o código. Na primeira execução, o widget extrai os ícones dos apps Claude e Codex instalados no seu PC. Sem os apps, ele mostra bolinhas coloridas no lugar.

## Limitações

- O endpoint de uso do Claude é **interno e não documentado**. A Anthropic pode mudá-lo a qualquer momento, e aí a parte do Claude para de funcionar até o widget ser atualizado.
- O login do Claude Code vence de tempos em tempos. O widget tenta renovar pelo próprio `claude`. Se não conseguir, o botão **Entrar** volta a aparecer.
- Os números do Codex só mudam depois que você usa o Codex, porque vêm dos registros das sessões.
- Só funciona no Windows.

## Aviso

Projeto independente, sem ligação com a Anthropic ou a OpenAI. Claude é marca da Anthropic. Codex e OpenAI são marcas da OpenAI.

## Licença

[MIT](LICENSE)
