const BGRedeemsView = {
  props: ["refreshKey"],
  data() {
    return { rows: [], error: '', note: '', filter: '' };
  },
  computed: {
    filtered() {
      if (!this.filter) return this.rows;
      const f = this.filter.toLowerCase();
      return this.rows.filter(r => JSON.stringify(r).toLowerCase().includes(f));
    },
    posted() { return this.filtered.filter(r => r.status === 'posted'); },
    shadow() { return this.filtered.filter(r => r.status === 'draft'); },
  },
  template: `
    <section class="panel bridge-panel">
      <header class="panel-head">
        <h2>赎回册</h2>
        <p class="hint">跨链桥铸赎守卫 · 影子赎只落分类草案，禁升已入账</p>
        <input class="filter" v-model="filter" placeholder="筛选关键字…" />
      </header>

      <details class="help-block">
        <summary>守卫台说明 · 赎回册</summary>
        <p>赎回册回写须已开挑战期锁；影子赎只落分类草案簿，不计入正式已入账；归类确认后由对账原子替换升正。</p>
        <p>对账不得把影子赎回计入已入账。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>已入账列仅收 posted + 正式凭证；影子单列联剔</li>
          <li>空桩：终局性预言机桥、合规筛查桥返回 501</li>
        </ul>
      </details>
      <p v-if="error" class="err">{{ error }}</p>

      <div class="stat-grid">
        <div class="stat"><span>已入账（posted）</span><b>{{ posted.length }}</b></div>
        <div class="stat"><span>影子草案（draft）</span><b>{{ shadow.length }}</b></div>
      </div>

      <h3>已入账列（仅正式）</h3>
      <table class="data-table" v-if="posted.length">
        <thead><tr><th>ID</th><th>册号</th><th>意图</th><th>金额</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="r in posted" :key="r.id">
            <td>{{ r.id }}</td><td class="mono">{{ r.book_code }}</td><td>{{ r.intent_id }}</td>
            <td class="mono">{{ r.redeem_amount }}</td><td>{{ r.status }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="hint">暂无已入账</p>

      <h3>影子分列（联剔，不计入已入账）</h3>
      <table class="data-table" v-if="shadow.length">
        <thead><tr><th>ID</th><th>册号</th><th>意图</th><th>金额</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="r in shadow" :key="r.id">
            <td>{{ r.id }}</td><td class="mono">{{ r.book_code }}</td><td>{{ r.intent_id }}</td>
            <td class="mono">{{ r.redeem_amount }}</td>
            <td><span class="badge stub">draft · 待归类</span></td>
          </tr>
        </tbody>
      </table>
      <p v-else class="hint">暂无影子草案</p>
    </section>
  `,
  async mounted() { await this.reload(); },
  watch: { refreshKey() { this.reload(); } },
  methods: {
    async reload() {
      try {
        this.rows = await BridgeAPI.list_redeems();
        this.error = '';
      } catch (e) { this.error = e.message; }
    },
  },
};
