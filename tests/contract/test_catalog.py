"""Contract tests for the catalog component (SRV-CAT-*)."""


def test_srv_cat_1(client):
    """200, 2 entries in file order; entry 1 has `availableWordListId` 1, `wordListDisplayName` "Short list for testing", `lang1` Finnish, `lang2` English, `csvFilename` `testdict_shorttest.csv`, `isAddedToUserWordLists` false, `userWordListId` null"""
    response = client.get("/shared-lists")
    assert response.status_code == 200
    lists = response.json()
    assert len(lists) == 2
    assert [entry["availableWordListId"] for entry in lists] == [1, 2]
    first = lists[0]
    assert first["availableWordListId"] == 1
    assert first["wordListDisplayName"] == "Short list for testing"
    assert first["lang1"] == "Finnish"
    assert first["lang2"] == "English"
    assert first["csvFilename"] == "testdict_shorttest.csv"
    assert first["isAddedToUserWordLists"] is False
    assert first["userWordListId"] is None
