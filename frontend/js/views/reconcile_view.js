const BGReconcileView = {
  props: ["refreshKey"],
  data() {
    return {
      summary: null, rows: [], ledger: null, drafts: [], error: '', note: '', filter: '',
      bridgeId: 1, runCode: '', runNote: '', rejectDetail: null, classifyNote: '',
    };
  },
  computed: {
    filtered() {
      if (!this.filter) return this.rows;
      const f = this.filter.toLowerCase();
      return this.rows.filter(r => JSON.stringify(r).toLowerCase().includes(f));
    },
    split() { return this.ledger || {}; },
    runTone() {
      if (!this.summary) return "pending";
      if (this.summary.green) return "green";
      return "warn";
    },
  },
  template: `
    <section class="panel bridge-panel">
      <header class="panel-head">
        <h2>对账跑批</h2>
        <p class="hint">对账不得把影子赎回计入已入账 · 累计与赎类分栏分簿</p>
        <input class="filter" v-model="filter" placeholder="筛选关键字…" />
      </header>

      <details class="help-block">
        <summary>守卫台说明 · 对账跑批</summary>
        <p>对账只许甲拒写（影子赎存在时整笔拒写、正式累计零增）或乙替换（影子只落分类草案簿，归类确认后原子替换）。禁止错类升栏。</p>
        <p>对账累计与赎类分栏必须分草案簿，禁止把原子替换做成跑批动画。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>写路径互斥：正式拒写 vs 影子升正（须择一）</li>
          <li>争用占位键：对账赎类互斥（互斥落败禁正式占桥锁）</li>
        </ul>
      </details>
      <p v-if="error" class="err">{{ error }}</p>
      <p v-if="note" class="msg ok">{{ note }}</p>

      <div class="actions">
        <label>桥 <input v-model.number="bridgeId" type="number" min="1" style="width:5rem" @change="reload" /></label>
        <input v-model="runCode" placeholder="跑批号" style="width:9rem" />
        <input v-model="runNote" placeholder="备注" style="width:11rem" />
        <button class="btn" @click="runReconcile('auto')">乙·分类跑批</button>
        <button class="btn" @click="runReconcile('posted')">甲·已入账口径（影子存在则拒写）</button>
      </div>

      <h3>赎类分列对照</h3>
      <div class="stat-grid">
        <div class="stat"><span>已入账列（仅正式）</span><b>{{ split.posted_redeem_rows ?? '—' }}</b></div>
        <div class="stat"><span>影子分列（联剔）</span><b>{{ split.shadow_redeem_rows ?? '—' }}</b></div>
        <div class="stat"><span>正式累计</span><b>{{ split.cumulative ?? '—' }}</b></div>
        <div class="stat"><span>待归类草案</span><b>{{ split.pending_class_drafts ?? '—' }}</b></div>
      </div>
      <p v-if="split.posted_rows_mismatch" class="err">已入账列出现非正式凭证行，联剔跨表对账失败</p>
      <p v-else-if="split.shadow_redeem_rows" class="badge stub">影子未归类：跑批禁止叠绿</p>
      <p v-else class="badge">已入账与影子分栏清</p>

      <h3>分类草案簿 · 影子赎只落此处</h3>
      <table class="data-table" v-if="drafts.length">
        <thead><tr><th>草案ID</th><th>册ID</th><th>意图</th><th>状态</th><th>归类</th></tr></thead>
        <tbody>
          <tr v-for="d in drafts" :key="d.id">
            <td>{{ d.id }}</td>
            <td>{{ d.book_id }}</td>
            <td>{{ d.intent_id }}</td>
            <td>{{ d.status }}</td>
            <td>
              <button v-if="d.status==='pending'" class="btn" @click="classify(d)">归类确认→已入账</button>
              <span v-else>{{ d.classify_as }}</span>
            </td>
          </tr>
        </tbody>
      </table>
      <p v-else class="hint">暂无分类草案</p>

      <h3>跑批记录（禁叠绿已入账）</h3>
      <table class="data-table" v-if="filtered.length">
        <thead><tr><th>ID</th><th>跑批号</th><th>状态</th><th>已入账</th><th>影子</th><th>累计</th><th>叠绿</th></tr></thead>
        <tbody>
          <tr v-for="r in filtered" :key="r.id">
            <td>{{ r.id }}</td>
            <td class="mono">{{ r.run_code }}</td>
            <td>{{ r.status }}</td>
            <td>{{ r.posted_redeem_rows }}</td>
            <td>{{ r.shadow_redeem_rows }}</td>
            <td>{{ r.cumulative }}</td>
            <td><span class="badge" :class="{ stub: !r.green }">{{ r.green ? '已叠绿' : '未叠绿' }}</span></td>
          </tr>
        </tbody>
      </table>
      <p v-else class="hint">暂无记录</p>

      <div v-if="rejectDetail" class="help-block">
        <strong>甲路径拒写 · 赎类分列对照</strong>
        <p>正式累计零增；对账正式累计 {{ rejectDetail.split.cumulative }}，已入账 {{ rejectDetail.split.posted_redeem_rows }}，影子 {{ rejectDetail.split.shadow_redeem_rows }}。</p>
      </div>
    </section>
  `,
  async mounted() { await this.reload(); },
  watch: { refreshKey() { this.reload(); } },
  methods: {
    async reload() {
      try {
        this.ledger = await BridgeAPI.reconcile_ledger(this.bridgeId);
        this.drafts = await BridgeAPI.reconcile_class_drafts(this.bridgeId);
        this.rows = await BridgeAPI.list_reconcile();
        this.error = '';
      } catch (e) { this.error = e.message; }
    },
    async runReconcile(mode) {
      this.rejectDetail = null;
      const code = this.runCode || ('RC-' + Date.now());
      try {
        this.summary = await BridgeAPI.run_reconcile({
          run_code: code, bridge_id: this.bridgeId, mode, note: this.runNote,
        });
        this.note = this.summary.green ? '跑批完成' : '跑批落 needs_classification，未叠绿';
        this.error = '';
      } catch (e) {
        if (e.status === 409) {
          this.rejectDetail = (e.detail && e.detail.split) ? e.detail : null;
          this.note = '';
          this.error = '甲路径拒写：' + e.message;
        } else {
          this.error = e.message;
        }
      }
      await this.reload();
    },
    async classify(d) {
      try {
        await BridgeAPI.classify_reconcile_draft(d.id, { classify_as: 'redeem_posted', note: this.classifyNote });
        this.note = '归类确认，原子替换完成';
        this.error = '';
      } catch (e) { this.error = e.message; }
      await this.reload();
    },
  },
};
