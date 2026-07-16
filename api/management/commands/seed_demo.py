"""Seed the six courses and eight restaurants used by the original MVP."""

from django.core.management.base import BaseCommand
from django.db import transaction

from api.models import Course, Restaurant


PHOTO_URLS = {
    "forest": "https://images.unsplash.com/photo-1670983245322-212a4b009cb9?auto=format&fit=crop&w=1400&q=80",
    "old_forest": "https://images.unsplash.com/photo-1662564882361-6fe6eabb8da2?auto=format&fit=crop&w=1400&q=80",
    "coast": "https://images.unsplash.com/photo-1562680802-9cf8b15f419d?auto=format&fit=crop&w=1400&q=80",
}


COURSES = (
    {
        "id": "saryeoni",
        "name": "사려니숲 초보길",
        "type": Course.Type.WALK,
        "type_label": "걷기",
        "distance": 6.2,
        "duration_min": 120,
        "difficulty": "쉬움",
        "region": "제주시 조천읍",
        "description": "삼나무 향을 따라 완만한 숲길을 걷는 입문 코스입니다. 그늘이 많아 천천히 걷기 좋습니다.",
        "image": PHOTO_URLS["forest"],
        "image_alt": "나무가 우거진 제주 사려니숲의 흙길",
        "start_name": "사려니숲길 붉은오름 입구",
        "end_name": "사려니숲길 북쪽 쉼터",
        "start_lat": 33.4086,
        "start_lng": 126.6414,
        "end_lat": 33.4223,
        "end_lng": 126.6261,
        "route": [
            [33.4086, 126.6414],
            [33.4108, 126.6389],
            [33.4131, 126.6368],
            [33.4162, 126.6339],
            [33.4193, 126.6301],
            [33.4223, 126.6261],
        ],
        "caution": "비 온 뒤에는 흙길이 미끄러울 수 있습니다. 입장 가능 시간과 통제 여부를 현장에서 확인해 주세요.",
        "supplies": ["미끄럼 방지 운동화", "물 500mL 이상", "얇은 겉옷"],
    },
    {
        "id": "aewol-handam",
        "name": "애월 한담 바다산책",
        "type": Course.Type.WALK,
        "type_label": "걷기",
        "distance": 4.6,
        "duration_min": 90,
        "difficulty": "쉬움",
        "region": "제주시 애월읍",
        "description": "곽지에서 한담까지 검은 현무암 해안과 푸른 바다를 가까이 보는 편안한 왕복 산책길입니다.",
        "image": PHOTO_URLS["coast"],
        "image_alt": "제주의 검은 현무암과 푸른 바다가 보이는 해안",
        "start_name": "곽지해수욕장 동쪽",
        "end_name": "한담해안산책로 전망대",
        "start_lat": 33.4508,
        "start_lng": 126.3046,
        "end_lat": 33.4594,
        "end_lng": 126.3106,
        "route": [
            [33.4508, 126.3046],
            [33.4525, 126.3052],
            [33.4540, 126.3066],
            [33.4558, 126.3073],
            [33.4578, 126.3089],
            [33.4594, 126.3106],
        ],
        "caution": "파도가 높은 날에는 해안 가까운 구간을 피하고, 젖은 현무암 위로 내려가지 마세요.",
        "supplies": ["바람막이", "햇빛 가리개", "물"],
    },
    {
        "id": "seongsan-run",
        "name": "성산 해맞이 러닝",
        "type": Course.Type.RUN,
        "type_label": "러닝",
        "distance": 5.4,
        "duration_min": 45,
        "difficulty": "보통",
        "region": "서귀포시 성산읍",
        "description": "성산일출봉과 바다를 바라보며 달리는 평지 중심 코스입니다. 이른 아침에 특히 여유롭습니다.",
        "image": PHOTO_URLS["coast"],
        "image_alt": "성산일출봉 주변의 바다와 해안 절벽",
        "start_name": "성산포항 공영주차장",
        "end_name": "광치기해변 북쪽",
        "start_lat": 33.4701,
        "start_lng": 126.9286,
        "end_lat": 33.4521,
        "end_lng": 126.9235,
        "route": [
            [33.4701, 126.9286],
            [33.4668, 126.9310],
            [33.4627, 126.9301],
            [33.4588, 126.9279],
            [33.4552, 126.9258],
            [33.4521, 126.9235],
        ],
        "caution": "관광객과 차량이 많은 시간에는 속도를 줄이고, 해안도로 횡단 시 신호를 확인해 주세요.",
        "supplies": ["러닝화", "반사 소재 의류", "휴대용 물"],
    },
    {
        "id": "bijarim",
        "name": "비자림 숨고르기길",
        "type": Course.Type.WALK,
        "type_label": "걷기",
        "distance": 3.2,
        "duration_min": 70,
        "difficulty": "쉬움",
        "region": "제주시 구좌읍",
        "description": "오래된 비자나무 사이를 천천히 걸으며 호흡을 고르는 짧은 숲 코스입니다.",
        "image": PHOTO_URLS["old_forest"],
        "image_alt": "햇빛이 스며드는 제주의 오래된 숲",
        "start_name": "비자림 매표소 앞",
        "end_name": "새천년 비자나무 쉼터",
        "start_lat": 33.4912,
        "start_lng": 126.8115,
        "end_lat": 33.4873,
        "end_lng": 126.8090,
        "route": [
            [33.4912, 126.8115],
            [33.4901, 126.8101],
            [33.4892, 126.8088],
            [33.4882, 126.8081],
            [33.4873, 126.8090],
        ],
        "caution": "관람로 밖으로 벗어나지 말고, 숲 보호를 위해 음식물은 지정 장소에서만 드세요.",
        "supplies": ["편한 운동화", "작은 물병", "우천 시 우산"],
    },
    {
        "id": "hamdeok-gimnyeong",
        "name": "함덕 바다빛 러닝",
        "type": Course.Type.RUN,
        "type_label": "러닝",
        "distance": 7.8,
        "duration_min": 60,
        "difficulty": "보통",
        "region": "제주시 조천읍",
        "description": "함덕의 밝은 바다와 낮은 해안도로를 잇는 왕복 러닝 코스입니다. 중간 쉼터가 충분합니다.",
        "image": PHOTO_URLS["coast"],
        "image_alt": "제주 동쪽 해안의 푸른 바다 풍경",
        "start_name": "함덕해수욕장 서우봉 입구",
        "end_name": "북촌포구 방파제 앞",
        "start_lat": 33.5433,
        "start_lng": 126.6695,
        "end_lat": 33.5488,
        "end_lng": 126.6898,
        "route": [
            [33.5433, 126.6695],
            [33.5451, 126.6736],
            [33.5463, 126.6780],
            [33.5477, 126.6822],
            [33.5484, 126.6864],
            [33.5488, 126.6898],
        ],
        "caution": "일부 구간은 보행자와 함께 사용합니다. 야간에는 조명이 약한 곳이 있어 밝은 옷을 권합니다.",
        "supplies": ["쿠션 좋은 러닝화", "반사 밴드", "물"],
    },
    {
        "id": "olle-seven",
        "name": "올레 7코스 맛보기",
        "type": Course.Type.WALK,
        "type_label": "걷기",
        "distance": 8.4,
        "duration_min": 170,
        "difficulty": "보통",
        "region": "서귀포시",
        "description": "외돌개에서 법환포구까지 바다와 마을을 번갈아 만나는 올레길 핵심 구간입니다.",
        "image": PHOTO_URLS["coast"],
        "image_alt": "제주 서귀포의 바다와 바위 절벽",
        "start_name": "외돌개 주차장",
        "end_name": "법환포구",
        "start_lat": 33.2400,
        "start_lng": 126.5457,
        "end_lat": 33.2372,
        "end_lng": 126.5153,
        "route": [
            [33.2400, 126.5457],
            [33.2385, 126.5402],
            [33.2375, 126.5342],
            [33.2367, 126.5280],
            [33.2366, 126.5214],
            [33.2372, 126.5153],
        ],
        "caution": "돌길과 계단이 섞여 있습니다. 해가 지기 전에 도착할 수 있도록 충분한 시간을 잡아 주세요.",
        "supplies": ["발목을 잡아주는 신발", "물 1L", "간단한 간식"],
    },
)


RESTAURANTS = (
    {
        "id": "saryeoni-bapsang",
        "course_ids": ["saryeoni", "bijarim"],
        "name": "교래 돌담밥상",
        "category": "제주 가정식",
        "distance": "차량 9분",
        "hours": "11:00–19:30",
        "description": "제철 나물과 제주 돼지 수육을 단정하게 내는 작은 마을 식당입니다.",
        "menu": "돔베고기 정식",
        "query": "제주 교래 돌담밥상",
        "lat": 33.4364,
        "lng": 126.6763,
    },
    {
        "id": "songdang-noodle",
        "course_ids": ["saryeoni", "bijarim"],
        "name": "송당 메밀집",
        "category": "메밀 요리",
        "distance": "차량 12분",
        "hours": "10:30–18:00",
        "description": "메밀 향이 또렷한 따뜻한 국수와 담백한 전을 맛볼 수 있습니다.",
        "menu": "제주 메밀국수",
        "query": "제주 송당 메밀국수",
        "lat": 33.4710,
        "lng": 126.7800,
    },
    {
        "id": "aewol-sea-table",
        "course_ids": ["aewol-handam"],
        "name": "애월 바당식탁",
        "category": "해산물 한식",
        "distance": "도보 8분",
        "hours": "11:30–20:00",
        "description": "한담 바다 가까이에서 제철 생선과 톳 반찬을 내는 소규모 식당입니다.",
        "menu": "옥돔구이 한상",
        "query": "제주 애월 바당식탁",
        "lat": 33.4612,
        "lng": 126.3123,
    },
    {
        "id": "aewol-millet",
        "course_ids": ["aewol-handam"],
        "name": "곽지 보리부엌",
        "category": "보리밥",
        "distance": "도보 12분",
        "hours": "11:00–18:30",
        "description": "구수한 보리밥과 직접 무친 계절 나물을 편안하게 즐기는 동네 밥집입니다.",
        "menu": "제주 나물 보리밥",
        "query": "제주 곽지 보리밥",
        "lat": 33.4492,
        "lng": 126.3070,
    },
    {
        "id": "seongsan-soup",
        "course_ids": ["seongsan-run"],
        "name": "성산 해녀국",
        "category": "제주 향토음식",
        "distance": "도보 7분",
        "hours": "07:30–17:00",
        "description": "달리기 뒤 따뜻하게 속을 채우기 좋은 성게 미역국과 보말죽을 냅니다.",
        "menu": "성게 미역국",
        "query": "제주 성산 성게미역국",
        "lat": 33.4682,
        "lng": 126.9312,
    },
    {
        "id": "seongsan-fish",
        "course_ids": ["seongsan-run"],
        "name": "광치기 생선방",
        "category": "생선구이",
        "distance": "차량 6분",
        "hours": "11:00–20:30",
        "description": "동쪽 바다에서 난 생선을 주문 즉시 구워 주는 가족 운영 식당입니다.",
        "menu": "갈치구이",
        "query": "제주 광치기 생선구이",
        "lat": 33.4527,
        "lng": 126.9191,
    },
    {
        "id": "hamdeok-noodle",
        "course_ids": ["hamdeok-gimnyeong"],
        "name": "함덕 고기국수집",
        "category": "제주 국수",
        "distance": "도보 6분",
        "hours": "10:00–20:00",
        "description": "진한 육수와 부드러운 돼지고기를 든든하게 담아내는 동네 국수집입니다.",
        "menu": "고기국수",
        "query": "제주 함덕 고기국수",
        "lat": 33.5418,
        "lng": 126.6680,
    },
    {
        "id": "beophwan-seafood",
        "course_ids": ["olle-seven"],
        "name": "법환 해녀밥상",
        "category": "해산물",
        "distance": "도보 9분",
        "hours": "11:00–19:00",
        "description": "법환포구 가까이에서 소라와 문어, 미역을 활용한 한 상을 만듭니다.",
        "menu": "해녀 모둠밥상",
        "query": "제주 법환포구 해산물",
        "lat": 33.2378,
        "lng": 126.5168,
    },
)


class Command(BaseCommand):
    help = "기존 혼디길 MVP의 샘플 코스 6개와 맛집 8개를 멱등하게 등록합니다."

    @transaction.atomic
    def handle(self, *args, **options):
        created_courses = 0
        updated_courses = 0
        created_restaurants = 0
        updated_restaurants = 0

        for sort_order, values in enumerate(COURSES, start=1):
            defaults = dict(values)
            course_id = defaults.pop("id")
            defaults.update(sort_order=sort_order, active=True)
            _course, created = Course.objects.update_or_create(id=course_id, defaults=defaults)
            created_courses += int(created)
            updated_courses += int(not created)

        for sort_order, values in enumerate(RESTAURANTS, start=1):
            defaults = dict(values)
            restaurant_id = defaults.pop("id")
            course_ids = defaults.pop("course_ids")
            defaults.update(sort_order=sort_order, active=True)
            restaurant, created = Restaurant.objects.update_or_create(id=restaurant_id, defaults=defaults)
            restaurant.courses.set(Course.objects.filter(id__in=course_ids))
            created_restaurants += int(created)
            updated_restaurants += int(not created)

        self.stdout.write(
            self.style.SUCCESS(
                "샘플 데이터 등록 완료: "
                f"코스 {created_courses}개 생성/{updated_courses}개 갱신, "
                f"맛집 {created_restaurants}개 생성/{updated_restaurants}개 갱신"
            )
        )
