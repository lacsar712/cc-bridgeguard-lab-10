const BGBridgesView = {
  props: ["refreshKey"],
  data() {
    return { rows: [], guard: null, guardId: 1, error: '', note: '', filter: '' };
  },
  computed: {
    filtered() {
      if (!this.filter) return this.rows;
      const f = this.filter.toLowerCase();
      return this.rows.filter(r => JSON.stringify(r).toLowerCase().includes(f));
    },
  },
  template: `
    <section class="panel bridge-panel">
      <header class="panel-head">
        <h2>跨链桥</h2>
        <p class="hint">跨链桥铸赎守卫 · 桥控页（只读对账赎类分栏）</p>
        <input class="filter" v-model="filter" placeholder="筛选关键字…" />
      </header>

      <details class="help-block">
        <summary>守卫台说明 · 跨链桥</summary>
        <p>桥控页只读对账赎类分栏：已入账列仅收正式赎回，影子赎联剔禁升已入账。</p>
        <p>桥卫细项：双铸互斥与锁额只读；对账不得把影子赎回计入已入账。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>双铸互斥：同一意图只得一张有效正式凭证</li>
          <li>空桩：终局性预言机桥、合规筛查桥返回 501</li>
        </ul>
      </details>
      <p v-if="error" class="err">{{ error }}</p>

      <table class="data-table" v-if="filtered.length">
        <thead><tr><th>ID</th><th>桥码</th><th>标题</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="r in filtered" :key="r.id">
            <td>{{ r.id }}</td>
            <td class="mono">{{ r.bridge_code }}</td>
            <td>{{ r.title }}</td>
            <td>{{ r.status }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="hint">暂无记录</p>

      <div class="actions">
        <label>桥ID <input v-model.number="guardId" type="number" min="1" style="width:5rem" /></label>
        <button class="btn" @click="loadGuard">只读对账赎类分栏</button>
      </div>
      <div v-if="guard">
        <div class="stat-grid">
          <div class="stat"><span>已入账列（仅正式）</span><b>{{ guard.posted_redeem_rows }}</b></div>
          <div class="stat"><span>影子分列（联剔）</span><b>{{ guard.shadow_redeem_rows }}</b></div>
        </div>
        <p v-if="guard.shadow_excluded_from_posted" class="badge">影子赎未入已入账列</p>
      </div>
    </section>
  `,
  async mounted() { await this.reload(); },
  watch: { refreshKey() { this.reload(); } },
  methods: {
    async reload() {
      try {
        this.rows = await BridgeAPI.list_bridges();
        this.error = '';
      } catch (e) { this.error = e.message; }
    },
    async loadGuard() {
      try {
        this.guard = await BridgeAPI.bridge_reconcile_guard(this.guardId);
        this.error = '';
      } catch (e) { this.error = e.message; }
    },
  },
};
