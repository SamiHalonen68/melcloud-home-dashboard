"""Tools: masking of personal data in dump_context output. No network."""
from app.tools.dump_context import mask


def test_mask_hides_personal_data_and_keeps_technical_fields():
    raw = {
        "id": "0b6f1c2e-aaaa-bbbb-cccc-1234567890ab",
        "firstname": "Matti", "lastname": "Meikäläinen", "email": "matti@example.com",
        "buildings": [{
            "id": "11112222-3333", "name": "Koti", "latitude": 60.1, "longitude": 24.9,
            "airToWaterUnits": [{
                "id": "ffff0000-9999", "givenDisplayName": "VILP", "macAddress": "AA:BB:CC:DD:EE:FF",
                "ftcModel": 3, "isConnected": True, "systemId": None,
                "capabilities": {"maxHeatOutput": 10, "hasZone2": False, "immersionHeaterCapacity": 0},
                "settings": [{"name": "SetTankWaterTemperature", "value": "50"}],
                "note": "contact admin@example.org",
            }],
        }],
    }
    m = mask(raw)
    assert m["id"] == "…90ab" and m["firstname"] == m["lastname"] == m["email"] == "***"
    b = m["buildings"][0]
    assert b["latitude"] == b["longitude"] == "***" and b["name"] == "***"     # often the street address
    u = b["airToWaterUnits"][0]
    assert u["macAddress"] == "***" and u["id"] == "…9999" and u["systemId"] is None
    assert u["ftcModel"] == 3 and u["isConnected"] is True and u["givenDisplayName"] == "VILP"
    assert u["capabilities"] == {"maxHeatOutput": 10, "hasZone2": False, "immersionHeaterCapacity": 0}
    assert u["settings"] == [{"name": "SetTankWaterTemperature", "value": "50"}]
    assert u["note"] == "contact ***"
