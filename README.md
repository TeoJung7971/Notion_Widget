# Notion Weekly Journal Widget

Notion `Weekly Journal` 데이터베이스에서 생성 시각이 가장 최신인 페이지를 Windows 바탕화면 위젯으로 표시합니다.

## 기능

- 최신 페이지 자동 선택 및 설정한 간격으로 자동 동기화 on/off
- 창 상단 드래그로 이동, 오른쪽 아래 모서리 드래그로 크기 조절
- 본문 스크롤
- `to_do` 체크박스를 위젯에서 바로 수정하고 Notion에 저장
- 연필 버튼으로 전체 페이지를 Notion에서 편집
- 창 위치와 크기 자동 기억
- 고해상도 DPI 렌더링과 `Ctrl` + `+`/`-` 글자 확대·축소 (`Ctrl` + `0` 초기화)
- 위젯 전체 배경색 `#FFFEFB`
- 창의 모든 변과 모서리를 드래그하여 크기 조절
- Notion의 굵게, 기울임, 밑줄, 취소선, 인라인 코드, 글자색, 배경색 표시
- 동기화 시 최상위 Toggle은 펼치고 하위 Toggle은 접힌 상태 유지
- 외부 Python 패키지 및 유료 프로그램 불필요

## 최초 설정

1. [Notion Integrations](https://www.notion.so/my-integrations)에서 `New integration`을 눌러 내부 Integration을 만듭니다.
2. Integration의 Content capability에서 읽기와 업데이트 권한을 허용합니다.
3. Notion의 `Weekly Journal` 페이지에서 `...` > `Connections`를 열고 만든 Integration을 연결합니다.
4. `run_widget.vbs`를 실행합니다.
5. 설정 창에 `Internal Integration Secret`을 입력합니다. Database ID는 미리 입력되어 있습니다.

토큰은 `%APPDATA%\NotionWeeklyWidget\config.json`에 Windows 사용자 계정 전용 DPAPI 암호문으로 저장됩니다. 평문으로 저장하지 않습니다.

## 사용법

- `↻`: 최신 페이지를 즉시 다시 불러옵니다.
- `✎`: 현재 페이지를 Notion에서 엽니다.
- `⚙`: 연결 설정, 자동 동기화 on/off 및 동기화 간격을 바꿉니다.
- `×`: 위젯을 닫습니다.
- 위젯 오른쪽 아래 `◢`: 크기를 조절합니다.

## Windows 시작 시 자동 실행

PowerShell 실행 정책을 변경하지 않고 다음 명령을 한 번 실행합니다.

```text
.\install_startup.cmd
```

자동 실행을 해제하려면 다음을 실행합니다.

```text
.\uninstall_startup.cmd
```

`.ps1` 파일은 PowerShell 실행 정책에 따라 차단될 수 있으므로 `.cmd` 설치 방식을 권장합니다.

## 개발 확인

```powershell
py -m unittest discover -s tests -v
py -m py_compile notion_widget.py
```
