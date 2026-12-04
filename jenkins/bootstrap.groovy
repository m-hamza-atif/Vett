import com.cloudbees.plugins.credentials.CredentialsScope
import com.cloudbees.plugins.credentials.SecretBytes
import com.cloudbees.plugins.credentials.SystemCredentialsProvider
import com.cloudbees.plugins.credentials.domains.Domain
import hudson.model.BooleanParameterDefinition
import hudson.model.ParametersDefinitionProperty
import hudson.plugins.git.BranchSpec
import hudson.plugins.git.GitSCM
import hudson.plugins.git.UserRemoteConfig
import hudson.security.FullControlOnceLoggedInAuthorizationStrategy
import hudson.security.HudsonPrivateSecurityRealm
import jenkins.model.Jenkins
import org.jenkinsci.plugins.plaincredentials.impl.FileCredentialsImpl
import org.jenkinsci.plugins.workflow.cps.CpsFlowDefinition
import org.jenkinsci.plugins.workflow.cps.CpsScmFlowDefinition
import org.jenkinsci.plugins.workflow.job.WorkflowJob

def jenkins = Jenkins.get()
def admin = 'vett-local'
if (!(jenkins.securityRealm instanceof HudsonPrivateSecurityRealm)) {
    def realm = new HudsonPrivateSecurityRealm(false)
    realm.createAccount(admin, new File('/vett-credentials/admin-password').text.trim())
    jenkins.setSecurityRealm(realm)
    def authorization = new FullControlOnceLoggedInAuthorizationStrategy()
    authorization.setAllowAnonymousRead(false)
    jenkins.setAuthorizationStrategy(authorization)
}
jenkins.setNumExecutors(1)
jenkins.setLabelString('vett-local')
jenkins.save()

def store = SystemCredentialsProvider.getInstance().getStore()
def domain = Domain.global()
def kubeconfig = new File('/vett-credentials/kubeconfig')
def credential = new FileCredentialsImpl(CredentialsScope.GLOBAL, 'vett-kind-kubeconfig',
    'Namespace-scoped Vett Kind delivery', 'config', SecretBytes.fromBytes(kubeconfig.bytes))
def previous = store.getCredentials(domain).find { it.id == credential.id }
if (previous) {
    store.updateCredentials(domain, previous, credential)
} else {
    store.addCredentials(domain, credential)
}

def rehearsal = jenkins.getItem('vett-rehearsal') ?: jenkins.createProject(WorkflowJob, 'vett-rehearsal')
rehearsal.setDescription('Unpublished Phase 3 source snapshot. The dev tag identifies the frozen worktree.')
rehearsal.setDefinition(new CpsFlowDefinition(new File('/vett-rehearsal/source/Jenkinsfile').text, true))
if (!rehearsal.getProperty(ParametersDefinitionProperty)) {
    rehearsal.addProperty(new ParametersDefinitionProperty(
        new BooleanParameterDefinition('DEMONSTRATE_FAILURE', false, 'Exercise the local rollback path.'),
        new BooleanParameterDefinition('RUN_EVALUATION', false, 'Run the full Kubernetes evaluation Job.')
    ))
}
rehearsal.save()

def branch = System.getenv('VETT_SCM_BRANCH')
if (branch) {
    def remote = jenkins.getItem('vett-delivery') ?: jenkins.createProject(WorkflowJob, 'vett-delivery')
    def scm = new GitSCM(
        [new UserRemoteConfig('https://github.com/m-hamza-atif/Vett.git', 'origin', null, null)],
        [new BranchSpec("*/${branch}")], false, [], null, null, []
    )
    remote.setDescription("Delivery from the authorized GitHub branch ${branch}")
    remote.setDefinition(new CpsScmFlowDefinition(scm, 'Jenkinsfile'))
    remote.save()
}
