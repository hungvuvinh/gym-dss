"""Khoảng cách địa lý dạng hàm thuần."""
import math

EARTH_RADIUS_KM = 6371.0088


def haversine_km(latitude1: float, longitude1: float, latitude2: float, longitude2: float) -> float:
    """Tính khoảng cách đường chim bay giữa hai tọa độ, theo km."""
    coordinates = (latitude1, longitude1, latitude2, longitude2)
    if not all(math.isfinite(value) for value in coordinates):
        raise ValueError("tọa độ phải là số hữu hạn")
    if not -90 <= latitude1 <= 90 or not -90 <= latitude2 <= 90:
        raise ValueError("vĩ độ phải nằm trong khoảng -90..90")
    if not -180 <= longitude1 <= 180 or not -180 <= longitude2 <= 180:
        raise ValueError("kinh độ phải nằm trong khoảng -180..180")

    lat1, lat2 = math.radians(latitude1), math.radians(latitude2)
    delta_lat = math.radians(latitude2 - latitude1)
    delta_lon = math.radians(longitude2 - longitude1)
    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, a)))
