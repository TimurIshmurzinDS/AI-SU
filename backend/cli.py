from backend.agents.llm_agents.energy_water_agent.agent import (
    EnergyWaterAgent,
)

from backend.ingestion.scanner import scan_directory


def show_files(files):

    print("\nPROJECT SOURCES\n")

    for index, file in enumerate(files, start=1):
        size_mb = file.size_bytes / 1024 / 1024

        print(
            f"[{index}] {file.name} "
            f"({file.extension}, {size_mb:.2f} MB)"
        )


def main():

    while True:

        print(
            """
===========================
 AI FOR ENERGY
===========================

1. Scan source files
2. Analyze source file
0. Exit
"""
        )

        command = input("> ").strip()

        if command == "1":

            files = scan_directory()

            show_files(files)

            print(
                f"\nFound: {len(files)} files"
            )

        elif command == "2":

            files = scan_directory()

            show_files(files)

            try:
                index = int(
                    input(
                        "\nSelect file number: "
                    )
                ) - 1

                source = files[index]

            except (
                ValueError,
                IndexError,
            ):
                print("Invalid file number.")
                continue

            print(
                f"\nAnalyzing: {source.name}"
            )

            agent = EnergyWaterAgent()

            analysis = agent.analyze_file(
                source
            )

            print(
                "\n"
                + analysis.model_dump_json(
                    indent=2
                )
            )

        elif command == "0":
            break

        else:
            print("Unknown command.")


if __name__ == "__main__":
    main()