const BGDashboardView = {
  props: ["refreshKey"],
  data() {
    return { summary: null, error: "", filter: "" };
  },
  computed: {
    cards() {
      const s = this.summary || {};
      return [
        { label: "公链", value: s.chains ?? "—" },
        { label: "跨链桥", value: s.bridges ?? "—" },
        { label: "锁定意图", value: s.lock_intents ?? "—" },
        { label: "封存见证", value: s.sealed_witnesses ?? "—" },
        { label: "正式凭证", value: s.official_vouchers ?? "—" },
        { label: "赎回已入账", value: s.posted_redeems ?? "—" },
        { label: "影子赎回（分列）", value: s.shadow_redeems ?? "—" },
        { label: "待归类草案", value: s.reconcile_pending_drafts ?? "—" },
      ];
    },
    mirage() {
      const s = this.summary || {};
      return (s.reconcile_mirage ?? 0) > 0;
    },
  },
  template: `
    <section class="panel bridge-panel">
      <header class="panel-head">
        <h2>运行总览</h2>
        <p class="hint">映证：已入账只含正式赎回，影子赎回单列联剔</p>
      </header>

      <details class="help-block">
        <summary>守卫口径说明</summary>
        <p>正式铸造凭证须先封存见证；赎回册回写须已开挑战期锁；原链释放在挑战满期且赎回册入账后方可执行。</p>
        <p>对账不得把影子赎回计入已入账；影子赎只落分类草案簿，归类确认后原子替换。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>已入账列 = posted + 正式凭证；影子单列</li>
          <li>空桩：终局性预言机桥、合规筛查桥返回 501</li>
        </ul>
      </details>

      <p v-if="error" class="err">{{ error }}</p>
      <p v-if="mirage" class="badge stub">对账存在未叠绿跑批：影子未归类，禁叠绿已入账</p>

      <div class="stat-grid">
        <div class="stat" v-for="c in cards" :key="c.label">
          <span>{{ c.label }}</span>
          <b>{{ c.value }}</b>
        </div>
      </div>
    </section>
  `,
  async mounted() {
    await this.load();
  },
  watch: {
    refreshKey() {
      this.load();
    },
  },
  methods: {
    async load() {
      try {
        this.summary = await BridgeAPI.dashboard();
        this.error = "";
      } catch (e) {
        this.error = e.message;
      }
    },
  },
};
