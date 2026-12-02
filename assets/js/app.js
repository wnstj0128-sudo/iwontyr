const state = {
  themes: [
    {
      name: "AI 반도체",
      phase: "confirmed",
      score: 84,
      summary: "미국 빅테크 투자와 HBM 공급망 기대가 국내 장비·소재로 확산 중",
      x: 10,
      y: 18
    },
    {
      name: "전력 인프라",
      phase: "early",
      score: 78,
      summary: "데이터센터 전력 수요가 변압기, 전선, 냉각 밸류체인으로 이동",
      x: 38,
      y: 44
    },
    {
      name: "바이오 플랫폼",
      phase: "watch",
      score: 62,
      summary: "개별 임상 뉴스는 강하지만 산업 전체 확산은 아직 제한적",
      x: 68,
      y: 20
    },
    {
      name: "방산·우주",
      phase: "crowded",
      score: 70,
      summary: "수주 기대는 견조하지만 단기 가격 반영도가 높아 검증 필요",
      x: 62,
      y: 64
    }
  ],
  links: [
    ["AI 반도체", "전력 인프라"],
    ["AI 반도체", "바이오 플랫폼"],
    ["전력 인프라", "방산·우주"]
  ],
  stocks: [
    { name: "삼성전자", theme: "AI 반도체", score: 76, verdict: "관찰" },
    { name: "SK하이닉스", theme: "AI 반도체", score: 83, verdict: "강세" },
    { name: "HD현대일렉트릭", theme: "전력 인프라", score: 79, verdict: "확인" },
    { name: "한화에어로스페이스", theme: "방산·우주", score: 68, verdict: "혼잡" }
  ],
  signals: [
    ["모멘텀", 82],
    ["밸류에이션", 51],
    ["퀄리티", 73],
    ["유동성", 69],
    ["심리·내러티브", 77],
    ["매크로", 58],
    ["시장구조", 64]
  ],
  evidence: [
    {
      title: "세계시장구조",
      body: "미국 성장주 주도와 한국 수출주의 민감도가 연결되어 있어 글로벌 리스크 온도를 함께 봅니다."
    },
    {
      title: "심리학",
      body: "확증편향과 군중추종을 줄이기 위해 찬성 근거와 반대 근거를 같은 화면에서 추적합니다."
    },
    {
      title: "경제학·경영학",
      body: "금리, 환율, 산업 사이클, 공급망 협상력을 테마 점수와 분리해 기록합니다."
    },
    {
      title: "논문·리서치",
      body: "논문은 매매 규칙으로 바로 쓰지 않고, 가설 생성과 검증 항목 설계에만 사용합니다."
    },
    {
      title: "세계뉴스",
      body: "뉴스는 원인보다 촉매로 취급하며 가격·거래대금 확인 전에는 점수 가중치를 제한합니다."
    }
  ],
  riskChecks: [
    ["아웃오브샘플", "pass", "학습 구간 밖에서도 방향성이 유지되는지 확인"],
    ["워크포워드", "warn", "시계열 순서를 지킨 반복 검증 필요"],
    ["파라미터 민감도", "pass", "기간과 임계값을 바꿔도 결론이 크게 흔들리지 않아야 함"],
    ["거래비용", "warn", "수수료, 슬리피지, 세금 반영 전 성과는 신뢰 제한"],
    ["국면 분리", "warn", "금리 상승·하락, 강달러·약달러 구간을 나눠 확인"],
    ["설명 가능성", "pass", "사람이 이해 가능한 투자 가설이 있어야 함"]
  ]
};

const phaseLabel = {
  early: "초기",
  confirmed: "확인",
  watch: "관찰",
  crowded: "혼잡"
};

function updateClock() {
  const clock = document.querySelector("#clock");
  const now = new Date();
  clock.textContent = now.toLocaleTimeString("ko-KR", {
    hour: "2-digit",
    minute: "2-digit"
  });
}

function setMetrics() {
  const marketHeat = Math.round(avg(state.signals.map(([, value]) => value)));
  const themeSpread = Math.round(avg(state.themes.map((theme) => theme.score)));
  const overfitRisk = Math.round(
    state.riskChecks.filter(([, status]) => status === "warn").length /
      state.riskChecks.length *
      100
  );

  document.querySelector("#marketHeat").textContent = marketHeat;
  document.querySelector("#themeSpread").textContent = themeSpread;
  document.querySelector("#overfitRisk").textContent = `${overfitRisk}%`;
}

function avg(values) {
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

function renderThemes() {
  const target = document.querySelector("#themeCards");
  target.innerHTML = state.themes
    .map((theme) => {
      const badgeClass = theme.phase === "crowded" ? "risk" : theme.phase === "watch" ? "warn" : "";
      return `
        <article class="theme-card">
          <header>
            <h4>${theme.name}</h4>
            <span class="badge ${badgeClass}">${phaseLabel[theme.phase]}</span>
          </header>
          <p>${theme.summary}</p>
        </article>
      `;
    })
    .join("");
}

function renderStocks() {
  document.querySelector("#stockRows").innerHTML = state.stocks
    .map(
      (stock) => `
        <tr>
          <th>${stock.name}</th>
          <td>${stock.theme}</td>
          <td>${stock.score}</td>
          <td>${stock.verdict}</td>
        </tr>
      `
    )
    .join("");
}

function renderFlowMap() {
  const target = document.querySelector("#flowMap");
  const nodes = new Map(state.themes.map((theme) => [theme.name, theme]));
  const links = state.links
    .map(([fromName, toName]) => {
      const from = nodes.get(fromName);
      const to = nodes.get(toName);
      const x1 = from.x + 10;
      const y1 = from.y + 7;
      const x2 = to.x + 10;
      const y2 = to.y + 7;
      const dx = x2 - x1;
      const dy = y2 - y1;
      const length = Math.sqrt(dx * dx + dy * dy);
      const angle = Math.atan2(dy, dx) * 180 / Math.PI;
      return `<span class="flow-link" style="left:${x1}%;top:${y1}%;width:${length}%;transform:rotate(${angle}deg)"></span>`;
    })
    .join("");

  const nodeMarkup = state.themes
    .map(
      (theme) => `
        <article class="flow-node" style="left:${theme.x}%;top:${theme.y}%">
          <strong>${theme.name}</strong>
          <span>${phaseLabel[theme.phase]} · ${theme.score}</span>
        </article>
      `
    )
    .join("");

  target.innerHTML = links + nodeMarkup;
}

function renderSignals() {
  document.querySelector("#signalBars").innerHTML = state.signals
    .map(
      ([name, value]) => `
        <div class="signal-row">
          <strong>${name}</strong>
          <div class="bar-track"><div class="bar-fill" style="width:${value}%"></div></div>
          <span>${value}</span>
        </div>
      `
    )
    .join("");
}

function renderEvidence() {
  document.querySelector("#evidenceList").innerHTML = state.evidence
    .map(
      (item) => `
        <article class="evidence-item">
          <h4>${item.title}</h4>
          <p>${item.body}</p>
        </article>
      `
    )
    .join("");
}

function renderRiskChecks() {
  document.querySelector("#riskChecks").innerHTML = state.riskChecks
    .map(([name, status, body]) => {
      const label = status === "pass" ? "통과" : "보강";
      const badgeClass = status === "pass" ? "" : "warn";
      return `
        <article class="check-row">
          <header>
            <h4>${name}</h4>
            <span class="badge ${badgeClass}">${label}</span>
          </header>
          <p>${body}</p>
        </article>
      `;
    })
    .join("");
}

function bindNavigation() {
  document.querySelectorAll(".nav-item").forEach((button) => {
    button.addEventListener("click", () => {
      document.querySelectorAll(".nav-item").forEach((item) => item.classList.remove("active"));
      document.querySelectorAll(".view").forEach((view) => view.classList.remove("active"));
      button.classList.add("active");
      document.querySelector(`#${button.dataset.view}`).classList.add("active");
    });
  });
}

function boot() {
  updateClock();
  setInterval(updateClock, 30000);
  setMetrics();
  renderThemes();
  renderStocks();
  renderFlowMap();
  renderSignals();
  renderEvidence();
  renderRiskChecks();
  bindNavigation();
}

boot();

