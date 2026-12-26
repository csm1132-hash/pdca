# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack
delegated: Python 표준 라이브러리 HTTP 서버 + SQLite + 순수 HTML/CSS/JS. 외부 패키지는 python-pptx 하나. 사내 PC 반입을 쉽게 하려고 선택했다.

## Users
매주 PDCA PPT(금주 실적, 차주 계획)를 내는 디스플레이 개발자 한 사람(OLED 모니터 선행 기술 검토, 선행 제품 개발 연구). 아침에 계획을 보고, 업무 중 들어온 일을 적고, 퇴근 전에 실적을 남긴다.

## Product Purpose
주말에 기억을 더듬어 PPT를 쓰는 일을 없앤다. 매일 조금씩 쌓인 기록과 메일 후보로 PPT가 만들어지면 성공이다.

## Operating Context
회사 메일은 클래식 Outlook. 사내 Cloud 환경에서는 아직 시험할 수 없어 파일럿은 가상 메일로 동작한다.

## Capabilities and Constraints
- 로컬에서만 실행한다. 외부 서버와 LLM을 쓰지 않는다.
- 메일 내용은 자동 확정하지 않고 후보로 보여 준다.
- 용어: 계획, 신규(계획에 없던 업무), 이월(다음 주로 넘긴 업무).
- (가정) 작성자는 본인 한 명, 알림은 09:00과 17:30, 한 주는 월~금.
- (미정) 회사 PPT 양식, 사내 보안 정책.

## Evidence on Hand
모든 업무와 메일은 가상 데이터다. 실제 회사 자료는 없다.

## Product Principles
1. 화면의 표가 곧 PPT의 표다.
2. 계획과 실적이 달라진 이유를 남긴다.
3. 메일에서 걸러 낸 것도 확인할 수 있게 한다.
4. 하루 입력은 1분 안에 끝나야 한다.
