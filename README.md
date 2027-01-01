# VIRAL MASTER AI

Plataforma desktop para planejar, produzir, validar e analisar vídeos com assistência de IA. A geração audiovisual pesada será feita por provedores na nuvem; o computador local não precisa gerar vídeo por GPU.

## Estado atual

**Fundação inicial em implementação.** Esta versão contém persistência local SQLite, diretórios de dados e testes automatizados. Interface gráfica, integrações com provedores e pipeline audiovisual serão adicionados em etapas verificáveis.

## Requisitos

- Windows 10/11 (desenvolvimento)
- Python 3.11 ou 3.12
- Não exige GPU dedicada para executar o núcleo

## Instalação para desenvolvimento

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
pytest
```

## Verificação rápida

```powershell
python -m viral_master_ai
```

O comando inicializa o banco local e informa o diretório de dados. Nenhuma chave de API é necessária para iniciar.

## Princípios

- Sem chaves ou credenciais no código-fonte.
- Funcionalidades externas só serão marcadas como disponíveis após conexão e teste reais.
- SQLite local para funcionamento offline.
- Provedores de vídeo/imagem executados remotamente, sem exigir geração local na GTX 1060.

## Próximas etapas

1. Fundação e CI.
2. Interface desktop PySide6.
3. Gerenciador de projetos e estúdio criativo.
4. Adaptadores de IA e roteamento de provedores.
5. Storyboard, mídia, validação e renderização.
6. Publicação e análise de desempenho.
