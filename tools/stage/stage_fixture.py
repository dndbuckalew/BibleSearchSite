"""Provider-free stage fixture for the approved four-case SQLite test."""
from time import sleep
from unittest.mock import MagicMock, patch
import os

from backend.services import ai_client, query_service
from backend.tests import reader_browser_fixture as fixture


def select(question):
    if question == "What does God say about fear?":
        return ["Isaiah 41:10", "Psalm 23:4"]
    return []


def reject_external(*args, **kwargs):
    raise AssertionError("External providers are disabled in the stage fixture")


def section_fixture(name):
    return (
        f"{name} preview. This is sample text for the protected Stage accordion test."
        "\n\n"
        "Use the More control to reveal this additional paragraph. "
        "The complete response is already in the browser. "
        "You can switch between the preview and the full text at any time."
        "\n\n"
        f"End of the {name.lower()} fixture."
    )


def reflection(_):
    sleep(2)
    return section_fixture("Reflection")


query_service.resolve_scripture_with_llm = select
ai_client.client.chat.completions.create = reject_external
fixture.scripture_get = reject_external
fixture.reflection = reflection
setup = fixture.ReaderContractTests.setUp


def local_setup(self):
    setup(self)
    os.environ["BTA_ENABLE_BSB_TEST"] = "0"
    self.enterContext(patch.object(query_service, "generate_free_context",
                                   return_value=section_fixture("Context")))
    self.enterContext(patch.object(query_service.QueryService, "_build_theme_interaction_result",
                                   return_value=MagicMock(central_conclusion=section_fixture("Summary"),
                                                          supporting_movements=[])))


fixture.ReaderContractTests.setUp = local_setup
app = fixture.app
