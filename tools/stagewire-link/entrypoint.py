"""PyInstaller entry point: absolute import so the frozen binary works standalone."""

from stagewire_link.cli import main

if __name__ == "__main__":
    main()
